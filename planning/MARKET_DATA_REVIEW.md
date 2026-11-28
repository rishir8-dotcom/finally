# Market Data Backend — Code Review (v2)

**Date:** 2026-11-28
**Scope:** `backend/app/market/` (8 modules, 614 statements), `backend/tests/market/` (9 files),
checked against `PLAN.md`, `MARKET_INTERFACE.md`, `MARKET_SIMULATOR.md`, `MASSIVE_API.md` and
`MARKET_DATA_DESIGN.md`. This replaces the February review in `planning/archive/MARKET_DATA_REVIEW.md`,
which covered the v1 code.

---

## 1. Verdict

**Ready for downstream use.** The v2 build closes every defect the planning docs list
(the `sip_timestamp` bug, missing fallback chain, no free-tier mode, `retries=3`,
module-level router, non-deterministic seeds). The architecture matches the contract, and the
tests use real `massive` models. That is the main lesson from v1.

None of the issues found blocks the next phase (DB, portfolio and API routes). Two of them
(§4.1 and §4.2) are cheap and should be fixed before the trade route goes in, because
they produce wrong numbers instead of errors. The free-tier rate-budget issue (§4.3) only shows
up with a free Massive key on a few days a year, and recovers within a minute.

---

## 2. Test results

Run on 2026-11-28 with the project venv (Python 3.13.15, `massive` 2.2.0).

| Check | Result |
|---|---|
| `pytest` | **152 passed**, 0 failed, 0 skipped, 1.9–2.2s |
| `pytest -W default` | no warnings |
| Coverage | **99%** (614 stmts, 9 missed) |
| `ruff check app/ tests/` | clean |
| `ruff format --check` | clean (22 files) |

> `uv run` failed inside the Claude Code sandbox (it couldn't open `~/.cache/uv`), so the
> commands were run as `.venv/bin/python -m pytest` and `.venv/bin/ruff`. That is the same
> environment `uv sync --extra dev` builds. Outside the sandbox, `uv run --extra dev pytest`
> works as documented.

### Uncovered lines

| Location | What it is | Matters? |
|---|---|---|
| `massive_client.py:136` | Real `RESTClient(...)` construction | No. Tests always inject a fake |
| `massive_client.py:218` | `_run()` calling `_refresh_eod()` | **Yes, a little.** No test drives EOD mode through the real loop. EOD tests call `_refresh_eod()` by hand |
| `massive_client.py:314-315` | `_refresh_eod()` when `_closes` is empty (retry after a failed first load) | Yes. That's the recovery path after `test_eod_no_session_found_is_a_soft_error` |
| `massive_client.py:355, 366` | `_write_eod` early return; `_session_close_ts` with no session | No |
| `simulator.py:207, 211` | `_track` guards (empty ticker; stopped) | No |
| `stream.py:38` | The route body: `StreamingResponse(...)` with headers | **Yes.** See §5.2 |

---

## 3. What's good

- **Contract fidelity.** Every row of `MARKET_INTERFACE.md` §13 and `MARKET_SIMULATOR.md` §11 is
  implemented. Normalization happens inside both sources, `get_tickers()` is sorted, `stop()` is
  idempotent and works without `start()`, and `validate_ticker` never raises.
- **The v1 lesson stuck.** `tests/market/fakes.py` builds `TickerSnapshot` / `GroupedDailyAgg`
  via `from_dict()` from wire-format JSON, and its docstring says why. A wrong attribute name
  would now fail the tests.
- **One conformance suite runs against both sources** (`test_conformance.py`). Adding a third
  source is a one-line parameter change.
- **The races the design calls out are closed.** The in-flight-removal guard
  (`ticker in self._tickers` after the thread returns) and the `_stopped` check both have
  real tests that remove a ticker mid-fetch.
- **No torn SSE frames.** All writes for one simulator tick (or one Massive poll) happen
  synchronously on the event loop with no `await` in between. The SSE generator runs on the same
  loop, so it can never see half a tick. Nothing in the code says so, but the design depends on it.
  See §5.4.
- **Simulator math is right and measured.** σ calibration, correlation structure and the
  positive-definite invariant are tested statistically, with fixed seeds and honest tolerances.
  The invariant is also asserted at import time in `seed_prices.py`. Internal state keeps
  full precision, which avoids the drift-killing rounding trap.
- **The task can't die quietly.** Both loops catch per-iteration exceptions. Massive re-raises
  `CancelledError` and only stops on auth failure, which is deliberate.
- **The factory does no I/O**, environment injection is testable, and bad numeric env values fall
  back to defaults with a warning instead of crashing startup.

---

## 4. Issues

Severity: **Medium** = wrong numbers or behaviour a user could hit. **Low** = edge case or
degraded behaviour. **Nit** = cleanliness. Each one marked *verified* was reproduced with a
script (output quoted).

### 4.1 Medium: sub-cent prices round to `0.0` in the cache *(verified)*

`PriceCache.update` rounds every price to 2dp (`cache.py:45`), by design. With Massive, a
watchlist ticker trading below $0.005 is stored as **`0.0`**:

```
PriceCache().update("PENNY", 0.004).price   →  0.0     get_price → 0.0
```

That breaks the contract's own rule (`MARKET_INTERFACE.md` §7: a price is never `0.0`). A trade
route that trusts `get_price()` would then fill a buy at $0 (zero cost, unlimited shares). Above
$0.005, sub-dollar prices keep only two significant digits ($0.0149 → $0.01, a 33% error), which
skews P&L. The simulator isn't affected, because its seed floor is $50.

**Fix (pick one):** round to 4dp below $1.00 (`round(price, 2 if price >= 1 else 4)`), or reject
non-positive prices in `update()`. Either way, the trade route should treat
`price is None or price <= 0` as 409, not only `None`.

### 4.2 Medium: EOD timestamp depends on the host time zone *(verified)*

`_session_close_ts()` uses `time.mktime(session.timetuple()) + 21h` (`massive_client.py:368`).
`mktime` reads the date as **local** midnight:

```
TZ=UTC               → 2026-11-27 21:00 UTC   (correct: 16:00 ET)
TZ=America/New_York  → 2026-11-28 02:00 UTC   (5h late: the next calendar day in UTC)
```

In Docker (UTC) it's right. Running the backend directly on a Mac (`uv run uvicorn …`, the
normal dev loop) puts every EOD timestamp 4–5h late, and for evening sessions on the wrong day.
The comment says "display-only, 1h slop is fine", but the slop is actually up to 5h plus the date.

**Fix:** `calendar.timegm(session.timetuple()) + 21 * 3600`, or
`datetime.combine(session, time(16), ZoneInfo("America/New_York")).timestamp()`. The second also
gets daylight saving time right.

### 4.3 Low: free-tier startup can exceed 5 requests/min; EOD mode ignores backoff *(verified)*

The free-tier budget is 5 requests/min (`MASSIVE_API.md` §3). On startup, EOD mode makes:

- 1 snapshot probe (the 403), then
- 1 grouped-daily call per day walked back, **back-to-back in one thread** (no spacing), then
- 13s later (`EOD_SPACING`), another walk back for the reference session.

On a Tuesday after a Monday market holiday:

```
requests in start(): 5; after ref pass (13s later): 6   (free tier = 5/min)
```

The 6th request gets a 429. `_on_error` doubles `_delay` and logs "next poll in 30s", but
`_next_delay()` in EOD mode returns `EOD_SPACING` (13s) whatever `_delay` is:

```
EOD next delay after 3x 429: 13.0
```

So the log is wrong, and it retries every 13s until the minute window clears. It recovers
on its own in about a minute. Ordinary Mondays come to exactly 5. A quick container restart on a
Monday also goes over.

**Fix:** in `_next_delay()`, use `max(self.EOD_SPACING, self._delay)` while `_ref_pending` or
`not _closes`. Also consider having the reference walk start from the empty days the first walk
already saw, or sleeping `EOD_SPACING` between walk-back requests.

### 4.4 Low: `classify()` can call an unrelated error a rate limit *(verified)*

`classify` checks `"429" in text` against the whole message (`massive_client.py:66`). A
`BadResponse` that isn't entitlement, auth or not-found falls through to that check, and its body
includes a hex `request_id`. A 32-character hex id contains `"429"` by chance about 1 time in 140:

```
classify(BadResponse('{"status":"ERROR","request_id":"ab429f","error":"bad param"}'))  →  'rate_limit'
```

The only effect is an unneeded backoff, but it's cheap to tighten: for `BadResponse`, look only
at the parsed body's `status` / `error` / `message`, and keep the `"429"` substring test for
`MaxRetryError` (whose text is `"too many 429 error responses"`).

### 4.5 Low: re-adding a ticker resets its simulated price

`GBMSimulator.remove_ticker` drops the ticker's state. A later `add_ticker` restarts it from
`initial_prices` or the seed. If AAPL has drifted to $196, removing it from the watchlist and
adding it back makes it jump to $190, and its "daily change %" resets to 0. No P&L is wrong
(the tracked-set rule keeps held tickers alive), but it looks odd in a demo.

**Optional fix:** keep a `_last_price` dict in `GBMSimulator` that outlives removal, and prefer it
over `initial_prices` and the seed when re-adding.

### 4.6 Low: SSE streams may delay container shutdown *(not verified; check when `main.py` is wired)*

`price_events` exits only when `request.is_disconnected()` or on cancellation. On SIGTERM,
uvicorn by default waits for in-flight responses before running lifespan shutdown. An open
browser tab keeps an SSE response in flight, so `docker stop` may sit for its 10s grace period
and then SIGKILL, skipping `source.stop()`. This is a known pattern with uvicorn and
long-lived streams.

**Fix when wiring the app:** run uvicorn with `--timeout-graceful-shutdown 3`, or give
`price_events` a shutdown `asyncio.Event` that the lifespan sets before `source.stop()`. Add
a check to the E2E plan: `docker stop` with a tab open finishes in under ~3s.

### 4.7 Nits

| # | Where | Note |
|---|---|---|
| a | `pyproject.toml` | `massive>=1.0.0`, but the code needs 2.x (`sip_timestamp`, `SnapshotMarketType`, the `massive` import name). Pin `massive>=2.2,<3`; the lockfile hides this today. |
| b | `pyproject.toml` | `rich` is a runtime dependency used only by `market_data_demo.py`. Move it to the `dev` extra to slim the image. |
| c | `massive_client.py:325-328` vs `:332-334` | When a new session closes, `_load_latest_session` rolls `_ref_closes` forward **and** sets `_ref_pending = False`, then `_refresh_eod` sets `_ref_pending = True` again. The result is correct (the second fetch also handles gaps), but it costs an extra request, and the two paths contradict each other. Keep one. |
| d | `massive_client.py:290` | `_last_update` is set after every snapshot poll, even one that wrote nothing (all tickers missing). The field is documented as "last successful cache write". |
| e | `interface.py` `set_tickers` / `add_ticker` | They don't check well-formedness, so `add_ticker("A B")` makes the simulator track and price `"A B"`. That's acceptable because the API layer must call `validate_ticker` first, but say so in the `add_ticker` docstring. |
| f | `simulator.py:168-170` | `start()` calls `_track` once per ticker, and each call rebuilds the Cholesky factor (n rebuilds of O(n³)). It's negligible at n=10. `GBMSimulator._add_ticker_internal` exists for batching but the adapter doesn't use it. |
| g | `stream.py:69` | `except CancelledError: pass` swallows cancellation. It's harmless under Starlette/anyio, but re-raising after cleanup is the safer idiom. |
| h | `factory.py` | `MASSIVE_EOD_REFRESH` has a 60s floor in code that isn't in `MARKET_INTERFACE.md` §9's env table. |
| i | `test_simulator_source.py` | `@pytest.mark.asyncio` on the class is redundant with `asyncio_mode = "auto"`. `test_exception_resilience` and `test_custom_event_probability` don't assert what their names say (the real resilience test is `test_loop_survives_a_failing_step`). |
| j | `tests/conftest.py` | The `event_loop_policy` fixture returns `asyncio.DefaultEventLoopPolicy()`, which is deprecated from Python 3.14. It's also the pytest-asyncio default, so the fixture can be deleted. |

---

## 5. Test-suite gaps

1. **EOD mode through the real loop.** Add one test that sets `EOD_SPACING` / `_eod_refresh` to
   ~0.01 and lets `_run()` do the reference pass and a refresh on its own. That covers
   `massive_client.py:218, 314-315`, and would have caught §4.3's backoff gap if it asserted on
   `_next_delay()` after a 429.
2. **An HTTP-level SSE test.** `test_stream.py`'s docstring promises "one end-to-end HTTP check",
   but `test_router_resolves_cache_lazily_via_getter` never makes a request, so the
   `StreamingResponse`, its `text/event-stream` media type and the three headers are untested
   (`stream.py:38`). Mount the router with a cache getter, hit it via `httpx.AsyncClient` +
   `ASGITransport` with a `FakeRequest`-style disconnect, and assert on headers and the first two
   frames.
3. **Conformance `stop` test is weak for Massive.** `test_stop_idempotent_and_halts_writes` sleeps
   50ms against a 2s poll interval, so it would pass even if `stop()` did nothing. Lower the
   Massive fixture's `_interval` the way `test_run_loop_survives_errors_and_resumes` does.
4. **Regression tests for §4.1, §4.2 and §4.4** once they're fixed: a sub-cent price, a
   `_session_close_ts` check under `TZ=America/New_York` (`monkeypatch.setenv` + `time.tzset()`),
   and a `BadResponse` whose `request_id` contains `429`.

---

## 6. Notes for the downstream (app-layer) agents

These aren't defects in `app/market/`. They're places the next phase can get wrong:

- **Trade route:** return 409 when `price is None or price <= 0` (see §4.1). Never fill at 0.
- **Call `sync_tracked_tickers` after every mutation**, including the LLM's trades and watchlist
  changes. For a buy of an untracked ticker, `await source.add_ticker(t)` *before* reading the
  price (`MARKET_INTERFACE.md` §8).
- **Validate before adding to the watchlist:** `await source.validate_ticker(t)`. The sources
  themselves will track any non-empty string (§4.7e).
- **SSE frames are full snapshots keyed by ticker.** The frontend must *replace* its map on each
  frame, not merge, or removed tickers will linger. `data: {}` means "nothing tracked".
- **Two change fields:** `direction` / `change` drive the flash (tick-over-tick).
  `day_change_percent` drives the watchlist column and may be `null`. Render `null` as "—".
- **Shutdown:** see §4.6 when writing `main.py` and the Dockerfile `CMD`.

---

## 7. Recommended actions, in order

1. Fix §4.1 (penny rounding) and §4.2 (time zone). Both are a few lines, plus a regression test each.
2. Add the two missing tests in §5.1–5.2 and tighten §5.3.
3. Fix §4.3 (EOD backoff) and §4.4 (`classify`).
4. Pin `massive>=2.2,<3` and move `rich` to dev (§4.7a–b).
5. Address §4.6 while wiring `main.py`.
6. The rest of §4.7 when convenient.

---

## 8. Resolution (2026-11-28, branch `fix/market-data-review-items`)

Every item above was fixed. After the fixes: **189 tests pass** (`-W error`, so no warnings),
**99% coverage** (`stream.py` now 100%), ruff lint and format are clean, and the demo runs.

| Item | Fix | Regression test |
|---|---|---|
| §4.1 sub-cent → `0.0` | `models.round_price()`: cents ≥ $1, 4 significant figures below. `ValueError` for ≤ 0 / NaN / inf, so nothing unpriceable is stored. A bad `reference_price` is dropped. `price_from_snapshot` and EOD closes skip non-positive values | `test_cache.py::test_sub_cent_price_is_never_zero`, `test_unpriceable_values_rejected_and_not_stored`, `test_models.py::test_round_price*`, `test_massive.py::test_sub_cent_snapshot_price_survives_the_cache`, `test_nonpositive_prices_never_returned` |
| §4.2 host-TZ timestamp | `session_close_ts()` = 16:00 `America/New_York` (handles DST). Added `tzdata` so slim images have the zone | `test_session_close_ts_ignores_host_time_zone` (UTC, New York, Tokyo; winter and summer) |
| §4.3 free-tier budget | Each request is timestamped (`_note_request`). EOD passes wait until the minute window has 2 free slots (`_budget_wait`) and honour the 429 backoff. The log reports the real next delay | `test_free_tier_budget_after_holiday_start`, `test_eod_rate_limit_backoff_is_honoured` |
| §4.4 `classify` | `BadResponse` is classified from its parsed body fields only. The `"429"` substring test applies only to non-`BadResponse` errors (`MaxRetryError`) | `test_classify_ignores_429_inside_request_id` |
| §4.5 re-add resets price | `GBMSimulator._last` keeps the price across removal (priority: last > initial > seed). The adapter keeps `_reference`, so daily change % holds | `test_readd_resumes_price_and_reference`, `test_readd_resumes_last_price_over_initial_and_seed` |
| §4.6 shutdown hang | **Verified, and worse than suspected:** with one SSE connection open, SIGTERM did not stop uvicorn at all (still running after 8s). With `--timeout-graceful-shutdown 2` it exited in 2.2s. The flag is now specified in `PLAN.md` §11, `MARKET_DATA_DESIGN.md` §11.2 and `backend/CLAUDE.md`, for whoever writes `main.py` and the Dockerfile | Manual probe. Belongs in the E2E suite once the container exists |
| §4.7a | `massive>=2.2,<3`. `uv.lock` regenerated | — |
| §4.7b | `rich` moved to the `dev` extra. The demo command is now `uv run --extra dev market_data_demo.py` | Demo smoke-run |
| §4.7c | `_refresh_eod` no longer re-flags `_ref_pending` after a roll-forward. One code path, one request | `test_eod_new_session_rolls_forward_without_extra_request` |
| §4.7d | `_last_update` is set only when a poll wrote something | `test_last_update_only_when_something_was_written` |
| §4.7e | The `add_ticker` docstring says callers must `validate_ticker` first | — |
| §4.7f | `GBMSimulator.add_tickers()`. `start()` rebuilds Cholesky once | `test_start_rebuilds_cholesky_once`, `test_add_tickers_batches_and_is_idempotent` |
| §4.7g | `price_events` lets `CancelledError` propagate | `test_cancellation_propagates` (was `test_cancellation_ends_quietly`) |
| §4.7h | The env table in `MARKET_INTERFACE.md` §9 notes the 60s floor | — |
| §4.7i | Removed the redundant class marker. The two weak tests now assert what their names say | `test_task_stays_alive_across_ticks`, `test_custom_event_probability_reaches_the_model` |
| §4.7j | Deprecated `event_loop_policy` fixture removed | Suite passes with `-W error` |
| §5.1 | EOD mode through the real `_run()` loop: empty first load → recovery → reference pass → refreshes | `test_eod_mode_through_the_real_loop` |
| §5.2 | Real ASGI request through FastAPI: status, media type, all three headers, first frames, lazy cache getter | `test_stream.py::test_http_endpoint_end_to_end` |
| §5.3 | The conformance fixture polls Massive every 10ms. The test first proves writes happen, then that they stop. **Mutation-checked:** with `stop()` stubbed to a no-op, both `[simulator]` and `[massive]` fail | `test_conformance.py::test_stop_idempotent_and_halts_writes` |

Docs updated to match: `MARKET_INTERFACE.md` (§3 rounding, §6.2 pacing, §9 env, §11 SSE),
`MARKET_SIMULATOR.md` §5 (re-add priority), `MARKET_DATA_DESIGN.md` (post-review note,
§3, §11.2), `MARKET_DATA_SUMMARY.md`, `PLAN.md` §11, `backend/CLAUDE.md`, `README.md`.

**For the app-layer agents:** §6 above still applies. The trade route's 409 check can now be
`price is None`, because the cache can no longer hold a zero price. The `<= 0` guard is no
longer needed, but it does no harm.
