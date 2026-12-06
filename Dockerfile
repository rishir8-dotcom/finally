# syntax=docker/dockerfile:1
#
# FinAlly — single-container image.
#   Stage 1 (node:22-slim):    build the Next.js static export -> frontend/out
#   Stage 2 (python:3.12-slim): FastAPI backend (uv) serving /api/* and the static export
#
# Build:  docker build -t finally .
# Run:    docker run -v finally-data:/app/db -p 8000:8000 --env-file .env finally

# ---------------------------------------------------------------------------
# Stage 1: frontend build
# ---------------------------------------------------------------------------
FROM node:22-slim AS frontend

WORKDIR /frontend
ENV NEXT_TELEMETRY_DISABLED=1

# Dependency layer: only re-run npm ci when the manifest/lockfile changes.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build && test -f out/index.html

# ---------------------------------------------------------------------------
# Stage 2: backend runtime
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependency layer: only re-resolved when pyproject.toml / uv.lock change.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Application code, then install the project itself into the venv.
COPY backend/ ./
RUN uv sync --frozen --no-dev

# Static frontend export served by FastAPI at /.
COPY --from=frontend /frontend/out /app/static

ENV STATIC_DIR=/app/static \
    DB_PATH=/app/db/finally.db

# SQLite lives on the volume mounted here.
RUN mkdir -p /app/db
VOLUME ["/app/db"]

EXPOSE 8000

# python:3.12-slim has no curl; use the stdlib.
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status == 200 else 1)" || exit 1

# --timeout-graceful-shutdown: open SSE streams never end on their own and would
# otherwise block shutdown indefinitely (MARKET_DATA_DESIGN.md §11.2).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "3"]
