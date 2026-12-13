# FinAlly Project - the Finance Ally

All project documentation is in the `planning` directory.

The key document is PLAN.md included in full below. Consult the other docs only when required.

The platform is built: every part of PLAN.md is implemented except the optional `deploy/` (AWS App Runner) stretch goal.

- Market data: summarized in `planning/MARKET_DATA_SUMMARY.md`, with more details in the `planning/archive` folder.
- Backend (FastAPI, SQLite, portfolio, chat/LLM): see `backend/CLAUDE.md`. The REST/SSE contract, mock LLM grammar and frontend `data-testid` hooks are in `planning/API_CONTRACT.md`.
- Frontend (Next.js static export): see `frontend/AGENTS.md`.
- Docker, start/stop scripts and environment variables: see `README.md`. E2E tests: see `test/README.md`.

@planning/PLAN.md