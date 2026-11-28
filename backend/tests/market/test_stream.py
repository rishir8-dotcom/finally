"""SSE stream tests: the event generator directly, plus an end-to-end ASGI request."""

import asyncio
import json

from fastapi import FastAPI

from app.market import PriceCache, create_stream_router
from app.market.stream import price_events


class FakeRequest:
    def __init__(self, polls_before_disconnect):
        self.n = polls_before_disconnect

    async def is_disconnected(self):
        self.n -= 1
        return self.n < 0


async def test_emits_retry_then_snapshot_then_only_on_change():
    cache = PriceCache()
    cache.update("AAPL", 190.0, reference_price=189.0)
    frames = [f async for f in price_events(cache, FakeRequest(3), interval=0.001)]
    assert frames[0] == "retry: 1000\n\n"
    data = [f for f in frames if f.startswith("data:")]
    assert len(data) == 1
    aapl = json.loads(data[0][5:])["AAPL"]
    assert aapl["price"] == 190.0 and aapl["reference_price"] == 189.0
    assert set(aapl) == {
        "ticker",
        "price",
        "previous_price",
        "timestamp",
        "reference_price",
        "change",
        "change_percent",
        "direction",
        "day_change",
        "day_change_percent",
    }


async def test_new_frame_on_each_version_change():
    cache = PriceCache()
    cache.update("AAPL", 1.0)
    gen = price_events(cache, FakeRequest(10), interval=0.001)
    await gen.__anext__()  # retry
    await gen.__anext__()  # first snapshot
    cache.update("AAPL", 2.0)
    frame = await gen.__anext__()
    assert json.loads(frame[5:])["AAPL"]["direction"] == "up"
    await gen.aclose()


async def test_empty_cache_emits_empty_map():
    frames = [f async for f in price_events(PriceCache(), FakeRequest(1), interval=0.001)]
    assert frames == ["retry: 1000\n\n", "data: {}\n\n"]


async def test_removal_emits_empty_map():
    cache = PriceCache()
    cache.update("AAPL", 1.0)
    gen = price_events(cache, FakeRequest(10), interval=0.001)
    await gen.__anext__()
    await gen.__anext__()  # retry, first snapshot
    cache.remove("AAPL")
    assert await gen.__anext__() == "data: {}\n\n"
    await gen.aclose()


async def test_heartbeat_when_idle():
    cache = PriceCache()
    cache.update("AAPL", 1.0)
    frames = [f async for f in price_events(cache, FakeRequest(5), interval=0.001, heartbeat=0.0)]
    assert ": ping\n\n" in frames


async def test_no_heartbeat_before_interval():
    cache = PriceCache()
    cache.update("AAPL", 1.0)
    frames = [f async for f in price_events(cache, FakeRequest(5), interval=0.001)]
    assert ": ping\n\n" not in frames


async def test_cancellation_propagates():
    """Review §4.7g: CancelledError is no longer swallowed: the task ends *cancelled*."""
    cache = PriceCache()

    async def consume():
        async for _ in price_events(cache, FakeRequest(10_000), interval=0.01):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.03)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled()


def test_router_factory_is_reentrant():
    r1 = create_stream_router(lambda: PriceCache())
    r2 = create_stream_router(lambda: PriceCache())
    assert len(r1.routes) == len(r2.routes) == 1
    assert r1.routes[0].path == "/api/stream/prices"


def test_router_resolves_cache_lazily_via_getter():
    """The lifespan creates the cache after the router is mounted: the getter bridges that."""
    app = FastAPI()
    holder = {}
    app.include_router(create_stream_router(lambda: holder["cache"]))
    route = next(r for r in app.routes if getattr(r, "path", "") == "/api/stream/prices")
    assert "GET" in route.methods
    holder["cache"] = PriceCache()  # set after mounting — no error at include time


async def test_http_endpoint_end_to_end():
    """Review §5.2: a real request through FastAPI: status, media type, headers and the
    first frames, with the cache resolved through the getter at request time."""
    app = FastAPI()
    holder = {}
    app.include_router(create_stream_router(lambda: holder["cache"], interval=0.005))
    holder["cache"] = PriceCache()
    holder["cache"].update("AAPL", 190.0, reference_price=189.0)

    messages: list[dict] = []
    got_two_frames = asyncio.Event()
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await got_two_frames.wait()  # then the "browser tab closes"
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)
        bodies = [m for m in messages if m["type"] == "http.response.body" and m.get("body")]
        if len(bodies) >= 2:
            got_two_frames.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/stream/prices",
        "raw_path": b"/api/stream/prices",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"test")],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    await asyncio.wait_for(app(scope, receive, send), timeout=5)

    start = messages[0]
    assert start["type"] == "http.response.start" and start["status"] == 200
    headers = {k.decode(): v.decode() for k, v in start["headers"]}
    assert headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"] == "no-cache"
    assert headers["connection"] == "keep-alive"
    assert headers["x-accel-buffering"] == "no"

    body = b"".join(m.get("body", b"") for m in messages[1:]).decode()
    assert body.startswith("retry: 1000\n\n")
    frame = next(line for line in body.split("\n\n") if line.startswith("data: "))
    assert json.loads(frame[6:])["AAPL"]["reference_price"] == 189.0
