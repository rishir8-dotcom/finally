# Market Data Backend — Summary

**Status:** Complete. Implements `MARKET_DATA_DESIGN.md` (v2), covering every checklist item in
`MARKET_INTERFACE.md` §13 and `MARKET_SIMULATOR.md` §11. 152 tests, 99% coverage, lint clean.

## What Was Built

A market data subsystem in `backend/app/market/` (8 modules) providing live simulated prices
or real Massive (Polygon.io) data behind one interface.

```
MarketDataSource (ABC)
├── SimulatorDataSource  →  correlated GBM (default, no API key)
└── MassiveDataSource    →  REST poller: snapshot mode (paid) / end-of-day mode (free)
        │
        ▼
   PriceCache (thread-safe, in-memory, versioned)
        │
        ├──→ SSE  GET /api/stream/prices
        ├──→ portfolio valuation / trade fills
        └──→ LLM context
```

| File | Purpose |
|------|---------|
| `models.py` | `PriceUpdate` — frozen; tick change (flash) + day change vs. `reference_price` |
| `cache.py` | `PriceCache` — 2dp rounding, keep-prior reference, version bumps on update and remove |
| `interface.py` | `MarketDataSource` ABC, `SourceStatus`, `normalize_ticker`, `is_well_formed` |
| `seed_prices.py` | Seed prices, σ/μ per ticker, correlation groups (PD invariant asserted), crc32 seed for unknowns |
| `simulator.py` | `GBMSimulator` (pure math, injected RNG) + `SimulatorDataSource` (async adapter) |
| `massive_client.py` | `MassiveDataSource` + pure helpers `to_unix_seconds`, `classify`, `price_from_snapshot` |
| `factory.py` | `create_market_data_source(cache, env=None, *, initial_prices=None)` |
| `stream.py` | `create_stream_router(get_cache)` + `price_events()` generator |

## What v2 Changed (vs. the original build)

- **Massive actually works against the real API.** The old poller read `last_trade.timestamp`
  (doesn't exist — it's `sip_timestamp`, in ns), so it never wrote a price. Now: price fallback
  chain `last_trade → min → day → prev_day`, timestamps normalized by magnitude.
- **Free-plan support.** Snapshot 403 → EOD mode: one grouped-daily call prices the whole
  market, refreshed hourly; the session before supplies `reference_price`.
- **Error handling.** `retries=0` on the client (the loop is the retry); errors classified as
  auth (stop, unhealthy), entitlement (→ EOD), rate limit (exponential backoff to 60s),
  transient (retry). 5 consecutive failures → unhealthy until the next success.
- **Daily change %.** `reference_price` / `day_change` / `day_change_percent` on every update.
- **Contract additions.** `set_tickers`, `validate_ticker`, `status()`, ticker normalization,
  sorted `get_tickers()`; adding a ticker wakes the Massive poller immediately.
- **Simulator.** Deterministic crc32 seed for unknown tickers (no fake P&L after restart),
  `initial_prices` for restart continuity, single seeded RNG, Cholesky fallback.
- **SSE.** Router built per call (no double registration), cache getter, heartbeat, `data: {}`
  on an empty cache so removed tickers clear.

## Tests

`backend/tests/market/` — 152 tests:

| Module | Covers |
|--------|--------|
| `test_conformance.py` | One contract suite run against both sources |
| `test_massive.py` | Helpers, snapshot mode, EOD mode, errors/backoff/health, validation — on real `massive` models via `fakes.py` |
| `test_simulator.py` | GBM math, σ calibration, correlation structure, PD for random mixes, determinism |
| `test_simulator_source.py` | Async adapter: lifecycle, reference, normalization, loop resilience |
| `test_stream.py` | SSE frames, change-only sends, empty map, heartbeat, router factory |
| `test_cache.py`, `test_models.py`, `test_factory.py` | Units, incl. concurrency and env injection |

## Usage for Downstream Code

```python
from app.market import PriceCache, create_market_data_source, create_stream_router

# Lifespan
cache = PriceCache()
source = create_market_data_source(cache, initial_prices=last_fill_by_held_ticker)
await source.start(watchlist | held_tickers)          # cache populated on return
app.include_router(create_stream_router(lambda: app.state.price_cache))

# After any watchlist change or trade
await source.set_tickers(watchlist | held_tickers)

# Reads
cache.get_price("AAPL")                                # float | None
await source.validate_ticker("PYPL")                   # before adding to the watchlist
source.status()                                        # for /api/health + header badge

# Shutdown
await source.stop()
```

App-layer wiring (lifespan, `sync_tracked_tickers`, routes, `/api/health`) is specified in
`MARKET_DATA_DESIGN.md` §11 and is built alongside the DB layer.

## Demo

```bash
cd backend && uv run market_data_demo.py
```
