#!/usr/bin/env bash
# Start FinAlly in Docker (macOS / Linux). Safe to run repeatedly.
#
# Usage: scripts/start_mac.sh [--build] [--no-open]
#   --build    rebuild the image even if it already exists
#   --no-open  don't open the browser
#
# Env overrides: FINALLY_PORT (default 8000)
set -euo pipefail

IMAGE="finally:latest"
CONTAINER="finally"
VOLUME="finally-data"
PORT="${FINALLY_PORT:-8000}"
URL="http://localhost:${PORT}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BUILD=0
OPEN=1
for arg in "$@"; do
  case "$arg" in
    --build) BUILD=1 ;;
    --no-open) OPEN=0 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "Error: docker is not installed (https://docs.docker.com/get-docker/)." >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Error: the Docker daemon is not running. Start Docker Desktop and try again." >&2
  exit 1
fi

# Build the image if missing or explicitly requested.
if [[ $BUILD -eq 1 ]] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Building $IMAGE ..."
  docker build -t "$IMAGE" "$ROOT"
  BUILD=1
fi

# Already running on the current image? Nothing to do.
if [[ $BUILD -eq 0 ]] && [[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" == "true" ]]; then
  echo "FinAlly is already running at $URL"
  exit 0
fi

# Replace any old/stopped container (the volume — and your data — is kept).
docker rm -f "$CONTAINER" >/dev/null 2>&1 || true

ENV_ARGS=()
if [[ -f "$ROOT/.env" ]]; then
  ENV_ARGS=(--env-file "$ROOT/.env")
else
  echo "Warning: no .env file found — starting with defaults (simulated market data)."
  echo "         AI chat needs ANTHROPIC_API_KEY; copy .env.example to .env and set it."
fi

docker run -d \
  --name "$CONTAINER" \
  -p "${PORT}:8000" \
  -v "${VOLUME}:/app/db" \
  ${ENV_ARGS[@]+"${ENV_ARGS[@]}"} \
  --restart unless-stopped \
  "$IMAGE" >/dev/null

printf "Waiting for FinAlly to become healthy"
for _ in $(seq 1 60); do
  if curl -fsS "$URL/api/health" >/dev/null 2>&1; then
    echo " ok"
    break
  fi
  if [[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" != "true" ]]; then
    echo
    echo "Error: container exited. Logs:" >&2
    docker logs --tail 50 "$CONTAINER" >&2 || true
    exit 1
  fi
  printf "."
  sleep 1
done

echo "FinAlly is running at $URL"
echo "Stop it with: scripts/stop_mac.sh"

if [[ $OPEN -eq 1 ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$URL" || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
fi
