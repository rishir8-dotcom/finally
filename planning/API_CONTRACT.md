# FinAlly Team Contract (set by the team lead — binding for all engineers)

Spec: planning/PLAN.md. Market data (backend/app/market/) is DONE — reuse it, don't rewrite it.
If you must deviate from this contract, message the lead (and affected teammates) first.

## Git
- Repo: /Users/rishisingh/Projects/finally. You work in your own git worktree on your own branch:
  backend → `feature/backend-api`, frontend → `feature/frontend-ui`, devops → `feature/devops`.
- Commit in small logical commits. Do NOT push, do NOT open PRs, do NOT touch `main`. The lead integrates.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
- Never commit `.env` or secrets.

## Layout / runtime
- FastAPI app object: `app.main:app` (file `backend/app/main.py`).
- Env vars read by backend:
  - `DB_PATH` (default: `<repo>/db/finally.db`; in container `/app/db/finally.db`). Create parent dir if missing.
  - `STATIC_DIR` (default: `backend/static`; in container `/app/static`). If the dir exists, mount it at `/` with
    `html=True` AFTER all `/api` routes. If missing, skip silently (dev mode).
  - `ANTHROPIC_API_KEY`, `MASSIVE_API_KEY`, `LLM_MOCK` as in PLAN.md §5. Backend loads `.env` from repo root if present
    (python-dotenv, never override real env).
- Frontend: Next.js + TypeScript + Tailwind, `output: 'export'`, build output in `frontend/out/`.
  Build command: `npm ci && npm run build`. All API calls are same-origin relative URLs (`/api/...`).
- Container: backend contents at `/app`, frontend `out/` copied to `/app/static`, uvicorn on 0.0.0.0:8000 with
  `--timeout-graceful-shutdown 3`. Volume `finally-data:/app/db`.

## REST API (JSON; errors are FastAPI style `{"detail": "<human readable>"}`)
Tickers are normalized `strip().upper()`. Numbers are plain JSON numbers.

PortfolioView = {
  "cash_balance": 10000.0, "positions_value": 0.0, "total_value": 10000.0,
  "unrealized_pnl": 0.0,
  "positions": [ { "ticker": "AAPL", "quantity": 10.0, "avg_cost": 190.0, "current_price": 191.2,
                   "market_value": 1912.0, "unrealized_pnl": 12.0, "unrealized_pnl_percent": 0.63 } ]
}   // unrealized_pnl_percent is a percent (0.63 means 0.63%). current_price falls back to avg_cost if unpriced.

- GET  /api/health → 200 `{"status":"ok","market":{source,mode,healthy,last_update,detail}}` (SourceStatus fields)
- GET  /api/portfolio → 200 PortfolioView
- POST /api/portfolio/trade body `{"ticker":"AAPL","quantity":5,"side":"buy"|"sell"}`
    → 200 `{"trade":{"id","ticker","side","quantity","price","executed_at"},"portfolio":PortfolioView}`
    → 400 invalid input / insufficient cash / insufficient shares; 409 ticker not priced yet.
    Quantity > 0, rounded to 4 dp. Selling entire position deletes the position row. Buying an untracked ticker
    adds it to the tracked set (and the ticker must be valid per source.validate_ticker). Snapshot recorded after each trade.
- GET  /api/portfolio/history → 200 `{"snapshots":[{"total_value":10000.0,"recorded_at":"ISO"}]}` oldest first.
- GET  /api/watchlist → 200 `{"watchlist":[{"ticker":"AAPL","added_at":"ISO","price":<PriceUpdate.to_dict()|null>}]}`
- POST /api/watchlist body `{"ticker":"PYPL"}` → 201 `{"ticker":"PYPL","added_at":"ISO"}`; 400 invalid ticker; 409 already present.
- DELETE /api/watchlist/{ticker} → 204; 404 if not in watchlist. Never blocked by open positions.
- GET  /api/chat → 200 `{"messages":[ChatMessage, ...]}` oldest first (last 50).
- POST /api/chat body `{"message":"..."}` → 200 `{"message": ChatMessage}` (the assistant message). Never 5xx for LLM
  failure — returns a graceful assistant message with `actions: []`.
  ChatMessage = {"id","role":"user"|"assistant","content","actions": [Action]|null,"created_at":"ISO"}
  Action = {"type":"trade","ticker","side","quantity","status":"success"|"failed"|"not_attempted","detail":str|null,"price":float|null}
         | {"type":"watchlist","ticker","action":"add"|"remove","status":"success"|"failed","detail":str|null}

## SSE
GET /api/stream/prices — existing, unchanged: each frame `data: {TICKER: PriceUpdate.to_dict(), ...}` full snapshot,
replace (don't merge). Fields: ticker, price, previous_price, timestamp, reference_price, change, change_percent,
direction, day_change, day_change_percent. `: ping` heartbeats.

## LLM mock (LLM_MOCK=true) — deterministic, used by E2E tests
Parse the user message case-insensitively:
- `buy <qty> <TICKER>`  → trade buy;  `sell <qty> <TICKER>` → trade sell
- `add <TICKER>` / `watch <TICKER>` → watchlist add;  `remove <TICKER>` / `unwatch <TICKER>` → watchlist remove
- Several commands may appear in one message (in order). Message text: `"Mock: executing your request."` if any
  command matched, else `"Mock: hello! I am FinAlly, your AI trading assistant."`
Real mode: Anthropic SDK, `claude-sonnet-5-5`, per PLAN.md §9 exactly.

## Frontend data-testid hooks (E2E relies on these — keep them)
- Header: `total-value`, `cash-balance`, `connection-status` (attr `data-status`="connected|reconnecting|disconnected"), `market-mode`
- Watchlist: `watchlist`, row `watchlist-row-{TICKER}`, `price-{TICKER}`, `watchlist-add-input`, `watchlist-add-button`,
  `watchlist-remove-{TICKER}`
- Charts: `main-chart`, `heatmap`, `pnl-chart`; each heatmap tile `heatmap-cell-{TICKER}` with attr `data-pnl`="up|down|flat"
- Trade bar: `trade-ticker`, `trade-quantity`, `buy-button`, `sell-button`, `trade-error`
- Positions: `positions-table`, row `position-row-{TICKER}`
- Chat: `chat-panel`, `chat-input`, `chat-send`, `chat-loading`, each message `chat-message` (attr `data-role`),
  each action result `chat-action` (attr `data-status`)

## Clarifications (backend implementation, `feature/backend-api`)
These refine, not change, the contract above.
- Request-body validation failures (missing field, wrong type) return **400** (not FastAPI's default 422),
  with `detail` as a single human-readable string.
- `POST /api/portfolio/trade`: an unknown/malformed ticker is 400 (`Unknown ticker` / `Invalid ticker`); selling a
  ticker you don't hold is 400 `Insufficient shares`. `side` is case-insensitive. 409 only when the ticker is valid
  but the source has no price yet (after a ~2s bounded wait).
- `POST /api/watchlist`: "already present" (409) is checked before ticker validation (400).
- `POST /api/chat`: an empty/whitespace message is 400. LLM failure returns 200 with a graceful assistant message and
  `actions: []`; both the user and assistant messages are stored.
- Chat execution order: all `trades` first (array order, stop at first failure, remaining are `not_attempted`), then
  all `watchlist_changes` (each independent; `success` or `failed`, e.g. "already in the watchlist"). In mock mode,
  commands keep their relative order within trades and within watchlist changes.
- A portfolio snapshot is recorded at startup, every 30s, and after each successful trade.
- On restart, held tickers start at their last fill price (fallback avg cost), so P&L doesn't jump.
