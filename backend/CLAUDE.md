# Backend — Developer Guide

## Project Setup

```bash
cd backend
uv sync --extra dev   # Install all dependencies including test/lint tools
```

## Market Data API

The market data subsystem lives in `app/market/` and knows nothing about the DB.
App code imports only from the package root:

```python
from app.market import (
    PriceCache, PriceUpdate, MarketDataSource, SourceStatus,
    create_market_data_source, create_stream_router,
    normalize_ticker, is_well_formed,
)
```

Full design: `planning/MARKET_DATA_DESIGN.md` (contract in `planning/MARKET_INTERFACE.md`).

### Core Types

- **`PriceUpdate`** — Frozen dataclass: `ticker`, `price`, `previous_price` (previous tick),
  `timestamp` (Unix seconds), `reference_price` (previous session close, may be `None`).
  Properties: `change`, `change_percent`, `direction` ("up"/"down"/"flat") — tick-over-tick,
  drive the flash; `day_change`, `day_change_percent` — vs. reference, `None` if unknown,
  drive "daily change %". `to_dict()` is the exact SSE/REST shape.

- **`PriceCache`** — Thread-safe in-memory store. Rounds prices to cents at $1 and above,
  and to 4 significant figures below $1. A price ≤ 0 or non-finite raises `ValueError`, so a
  cached price is never `0`. Routes still treat `get_price() is None` as 409 (not priced yet).
  - `update(ticker, price, *, timestamp=None, reference_price=None) -> PriceUpdate`
    — omitting `reference_price` keeps the prior entry's reference
  - `get(ticker)`, `get_price(ticker)` (→ `None` if unpriced), `get_all()`, `remove(ticker)`
  - `version` — bumps on every update and every effective remove (SSE change detection)
  - `len(cache)`, `ticker in cache`

- **`MarketDataSource`** — ABC implemented by `SimulatorDataSource` and `MassiveDataSource`.
  - `await start(tickers)` — cache is populated before it returns
  - `await add_ticker(t)` / `await remove_ticker(t)` / `await set_tickers(iterable)` — normalize
    (`strip().upper()`) and are idempotent; `set_tickers` reconciles to exactly that set
  - `get_tickers()` — sorted copy
  - `await validate_ticker(t)` — never raises; simulator: well-formed; Massive: really exists
  - `status() -> SourceStatus(source, mode, healthy, last_update, detail)` — for `/api/health`
    and the header badge (`mode`: simulated / realtime / delayed / eod / starting)
  - `await stop()` — idempotent, no cache writes afterwards

- **`create_market_data_source(cache, env=None, *, initial_prices=None)`** — Returns an
  unstarted source; no I/O. `MASSIVE_API_KEY` set → Massive, else simulator. Pass
  `initial_prices={ticker: last_fill}` for held positions so P&L doesn't jump on restart.
  Optional env: `MASSIVE_POLL_INTERVAL`, `MASSIVE_EOD_REFRESH`, `MASSIVE_REALTIME`.

### Tracked tickers

Tracked set = watchlist ∪ open positions (`PLAN.md` §6). After every watchlist change or
trade, call `await source.set_tickers(watchlist | positions)`; keep that rule in one
app-layer helper (see `MARKET_DATA_DESIGN.md` §11).

### SSE Streaming

```python
app.include_router(create_stream_router(lambda: app.state.price_cache))
# GET /api/stream/prices (text/event-stream)
```

Takes a cache *getter* so the lifespan can create the cache after the router is mounted.
Sends `retry: 1000`, then a full `{ticker: PriceUpdate.to_dict()}` snapshot whenever the
cache version changes (checked every 500ms), `: ping` after 15s idle, and `data: {}` when
the cache is empty. Clients replace their state with each frame rather than merging.

Run uvicorn with `--timeout-graceful-shutdown 3`. An open SSE stream otherwise blocks
shutdown forever, and `source.stop()` never runs (measured; `MARKET_DATA_DESIGN.md` §11.2).

### Seed Data

Default tickers: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX. Seed prices,
per-ticker volatility/drift and correlation groups are in `app/market/seed_prices.py`.
Unknown tickers get a deterministic crc32-derived seed price ($50–$300).

## Running Tests

```bash
uv run --extra dev pytest -v              # All tests
uv run --extra dev pytest --cov=app       # With coverage
uv run --extra dev ruff check app/ tests/ # Lint
```

Massive tests use `tests/market/fakes.py` (`FakeRESTClient` built from real `massive`
models). Never `MagicMock` a massive model. `tests/market/test_conformance.py` runs one
contract suite against both sources — add any new source to its parameters.

## Demo

```bash
uv run --extra dev market_data_demo.py              # 30s live dashboard + PASS/FAIL checks
uv run --extra dev market_data_demo.py --plain      # no full-screen UI (CI / logs)
uv run --extra dev market_data_demo.py --duration 60
```

Runs simulator → cache → SSE `price_events()` and draws the dashboard from the SSE frames.
Adds and later removes PYPL mid-run. Exits 0 only if every check passes.
