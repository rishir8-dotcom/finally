"""SSE endpoint: GET /api/stream/prices.

Wire format: `retry: 1000` first; then a full `{ticker: PriceUpdate.to_dict()}`
snapshot whenever the cache version changes (checked every `interval`); a
`: ping` comment after `heartbeat` seconds of silence. An empty cache sends
`data: {}` so clients can clear removed tickers. Clients replace, not merge.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator, Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from .cache import PriceCache

SSE_HEADERS = {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}


def create_stream_router(
    get_cache: Callable[[], PriceCache],
    *,
    interval: float = 0.5,
    heartbeat: float = 15.0,
) -> APIRouter:
    """Build a fresh router per call (safe to call more than once)."""
    router = APIRouter(prefix="/api/stream", tags=["streaming"])

    @router.get("/prices")
    async def stream_prices(request: Request) -> StreamingResponse:
        return StreamingResponse(
            price_events(get_cache(), request, interval=interval, heartbeat=heartbeat),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    return router


async def price_events(
    cache: PriceCache,
    request: Request,
    *,
    interval: float = 0.5,
    heartbeat: float = 15.0,
) -> AsyncGenerator[str, None]:
    yield "retry: 1000\n\n"
    last_version = -1
    last_sent = time.monotonic()
    # Ends when the client disconnects, or by cancellation (CancelledError propagates).
    # uvicorn waits for open streams before shutting down, and an SSE stream never ends
    # by itself: run it with --timeout-graceful-shutdown (MARKET_DATA_DESIGN.md §11.2).
    while not await request.is_disconnected():
        version = cache.version
        if version != last_version:
            last_version = version
            payload = {t: u.to_dict() for t, u in cache.get_all().items()}
            yield f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"
            last_sent = time.monotonic()
        elif time.monotonic() - last_sent >= heartbeat:
            yield ": ping\n\n"
            last_sent = time.monotonic()
        await asyncio.sleep(interval)
