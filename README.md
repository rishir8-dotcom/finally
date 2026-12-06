# FinAlly — AI Trading Workstation

FinAlly is an AI-powered trading workstation. It streams live market data, runs a simulated
$10,000 portfolio, and includes an AI chat assistant that can analyze your positions and
place trades for you. It looks like a Bloomberg terminal with an AI copilot.

Coding agents built all of it, as the capstone project for an agentic AI coding course.
The full specification is in [`planning/PLAN.md`](planning/PLAN.md).

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) installed and running.

```bash
cp .env.example .env        # then set ANTHROPIC_API_KEY (needed for AI chat)
./scripts/start_mac.sh      # macOS / Linux
```

```powershell
Copy-Item .env.example .env
.\scripts\start_windows.ps1 # Windows PowerShell
```

The script builds the image (the first time only) and starts the container. It then opens
**http://localhost:8000**. You don't need to log in or sign up.

Your portfolio is stored in the Docker volume `finally-data`, so it survives restarts.

### Scripts

| Script | What it does |
| --- | --- |
| `scripts/start_mac.sh [--build] [--no-open]` | Builds the image if it is missing (`--build` forces a rebuild), starts the container, waits for it to be healthy, and opens the browser. Running it again while the app is up does nothing. |
| `scripts/stop_mac.sh` | Stops and removes the container. The data volume is kept. |
| `scripts/start_windows.ps1 [-Build] [-NoOpen]` | PowerShell version of the start script |
| `scripts/stop_windows.ps1` | PowerShell version of the stop script |

All the scripts are safe to run more than once. To use a different host port, set
`FINALLY_PORT=9000`. If `.env` is missing, the app still starts with simulated prices,
but AI chat needs `ANTHROPIC_API_KEY` (or `LLM_MOCK=true`).

### Docker directly / Compose

```bash
docker build -t finally .
docker run -v finally-data:/app/db -p 8000:8000 --env-file .env finally
# or
docker compose up -d --build      # docker compose down to stop (the volume is kept)
```

To reset all data: `docker volume rm finally-data`. Stop the app before you run this.

## Environment variables

Copy `.env.example` to `.env`:

| Variable | Required | Description |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | For AI chat | Anthropic API key. The chat uses Claude Sonnet 5.5. |
| `MASSIVE_API_KEY` | No | Massive (Polygon.io) key for real market data. Leave it empty to use the built-in simulator. |
| `LLM_MOCK` | No | Set to `true` for deterministic mock AI replies. Used for testing; no API key needed. |

## Architecture

All of FinAlly runs in one container on port 8000:

- **Frontend**: Next.js + TypeScript + Tailwind, built as a static export and served by FastAPI
- **Backend**: FastAPI (Python, managed with `uv`). It serves REST under `/api/*` and SSE price streaming at `/api/stream/prices`.
- **Database**: SQLite at `/app/db/finally.db` on the `finally-data` volume. It is created and seeded automatically.
- **AI**: Anthropic SDK with structured outputs. The assistant can execute trades and change the watchlist.
- **Market data**: a GBM simulator (the default), or the Massive REST API when a key is set

```
finally/
├── frontend/    # Next.js static export
├── backend/     # FastAPI uv project (API, SSE, market data, LLM, SQLite)
├── planning/    # Specification and agent contracts
├── scripts/     # Start/stop helpers
├── test/        # Playwright E2E tests + docker-compose.test.yml
├── db/          # SQLite volume mount point (runtime)
├── Dockerfile   # Multi-stage build (Node → Python)
└── docker-compose.yml
```

## Development

```bash
# Backend
cd backend
uv sync --extra dev
uv run --extra dev pytest -v                            # unit tests
LLM_MOCK=true uv run uvicorn app.main:app --reload      # API on :8000

# Frontend
cd frontend
npm ci
npm run dev        # dev server; API calls go to /api/* on the same origin
npm run build      # static export to frontend/out/
```

For more detail, see [`backend/README.md`](backend/README.md) and
[`planning/MARKET_DATA_SUMMARY.md`](planning/MARKET_DATA_SUMMARY.md).

## Testing

- **Backend unit tests**: `cd backend && uv run --extra dev pytest`
- **Frontend unit tests**: `cd frontend && npm test`
- **E2E tests** (Playwright, mock LLM, fresh DB). Run this from the repo root:

  ```bash
  docker compose -f test/docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from playwright
  docker compose -f test/docker-compose.test.yml down -v
  ```

  See [`test/README.md`](test/README.md) for how to run the tests locally.

## License

See [LICENSE](LICENSE).
