# FinAlly E2E tests (Playwright)

End-to-end tests that drive the real app in Chromium. They cover every scenario in
PLAN.md §12: fresh start, watchlist add/remove, buy, sell, portfolio visualization,
AI chat (mock LLM), and SSE reconnection.

The tests depend on:

- the `data-testid` hooks and REST shapes in the team contract
- the deterministic mock LLM (`LLM_MOCK=true`). Its grammar: `buy <qty> <T>`, `sell <qty> <T>`,
  `add <T>`, `watch <T>`, `remove <T>`, `unwatch <T>`

The app has one user and one SQLite database, so specs run **one at a time, in file-name
order** (`01-…` to `06-…`). They also need a **fresh database**: `01-fresh-start` checks for
the $10,000 starting balance and the default watchlist.

## Option 1: Docker Compose (recommended, nothing to install)

From the repo root:

```bash
docker compose -f test/docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from playwright
docker compose -f test/docker-compose.test.yml down -v
```

This builds the app image and starts it with `LLM_MOCK=true`, the simulator, and a throwaway
database on tmpfs. It then waits for `/api/health` and runs the suite in
`mcr.microsoft.com/playwright`. The exit code is the test result. The HTML report is
written to `test/playwright-report/`.

## Option 2: Local Playwright against a running app

```bash
# 1. Start the app with the mock LLM and a fresh DB volume
docker volume rm finally-e2e-local 2>/dev/null
docker build -t finally .
docker run -d --rm --name finally-e2e -p 8000:8000 -e LLM_MOCK=true -v finally-e2e-local:/app/db finally

# 2. Run the tests
cd test
npm ci
npx playwright install chromium
npx playwright test                     # BASE_URL defaults to http://localhost:8000
BASE_URL=http://localhost:9000 npx playwright test   # or point at another instance
npx playwright show-report              # open the HTML report

docker rm -f finally-e2e
```

You can also run against the backend in dev mode: `cd backend && LLM_MOCK=true
DB_PATH=/tmp/e2e.db STATIC_DIR=../frontend/out uv run uvicorn app.main:app --port 8000`, after
running `npm run build` in `frontend/`. Delete the DB file before each run.

## Keeping versions in sync

The `@playwright/test` version in `package.json` must match the image tag in
`docker-compose.test.yml` (currently `1.65.2`). If you bump one, bump the other.
