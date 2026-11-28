"""One contract suite, run against both MarketDataSource implementations."""

import asyncio

import pytest

from app.market import MarketDataSource, PriceCache, SourceStatus
from app.market.massive_client import MassiveDataSource
from app.market.simulator import SimulatorDataSource

from .fakes import FakeRESTClient, snap

UNIVERSE = ["AAPL", "GOOGL", "MSFT", "PYPL", "TSLA"]


def make_sim(cache):
    return SimulatorDataSource(cache, update_interval=0.01, seed=1)


def make_massive(cache):
    fake = FakeRESTClient(snapshots={t: snap(t, 100.0 + i, 99.0) for i, t in enumerate(UNIVERSE)})
    src = MassiveDataSource("k", cache, poll_interval=2.0, client=fake)
    # Poll fast (bypassing the 2s floor) so "stop halts writes" is a real check:
    # against a 2s interval a 50ms sleep would pass even if stop() did nothing.
    src._interval = src._delay = 0.01
    return src


@pytest.fixture(params=[make_sim, make_massive], ids=["simulator", "massive"])
async def source(request):
    cache = PriceCache()
    src = request.param(cache)
    yield src, cache
    await src.stop()


async def test_is_a_market_data_source(source):
    src, _ = source
    assert isinstance(src, MarketDataSource)


async def test_start_populates_cache_before_returning(source):
    src, cache = source
    await src.start(["AAPL", "googl "])
    assert src.get_tickers() == ["AAPL", "GOOGL"]
    assert cache.get_price("AAPL") is not None and cache.get_price("GOOGL") is not None
    assert cache.get("AAPL").reference_price is not None


async def test_add_remove_idempotent_and_normalized(source):
    src, cache = source
    await src.start(["AAPL"])
    await src.add_ticker(" msft")
    await src.add_ticker("MSFT")
    assert src.get_tickers() == ["AAPL", "MSFT"]
    # Let a wake-poll (Massive) land so MSFT is actually in the cache before removal
    for _ in range(50):
        if "MSFT" in cache:
            break
        await asyncio.sleep(0.02)
    v = cache.version
    await src.remove_ticker("msft")
    await src.remove_ticker("MSFT")
    assert "MSFT" not in cache and src.get_tickers() == ["AAPL"]
    assert cache.version >= v + 1


async def test_set_tickers_reconciles(source):
    src, _ = source
    await src.start(["AAPL", "GOOGL"])
    await src.set_tickers({"googl", "TSLA", "  "})
    assert src.get_tickers() == ["GOOGL", "TSLA"]


async def test_get_tickers_is_a_sorted_copy(source):
    src, _ = source
    await src.start(["TSLA", "AAPL"])
    got = src.get_tickers()
    got.append("X")
    assert src.get_tickers() == ["AAPL", "TSLA"]


async def test_stop_idempotent_and_halts_writes(source):
    src, cache = source
    await src.start(["AAPL"])
    v = cache.version
    for _ in range(50):  # prove the source is actively writing before we stop it
        if cache.version > v:
            break
        await asyncio.sleep(0.01)
    assert cache.version > v
    await src.stop()
    await src.stop()
    v = cache.version
    await asyncio.sleep(0.1)
    assert cache.version == v


async def test_stop_without_start_and_status_never_raise(source):
    src, _ = source
    assert isinstance(src.status(), SourceStatus)
    await src.stop()


async def test_validate_rejects_malformed(source):
    src, _ = source
    await src.start(["AAPL"])
    assert await src.validate_ticker("aapl") is True
    for bad in ["", "1ABC", "TOO-LONG-TICKER", "A B", "$X"]:
        assert await src.validate_ticker(bad) is False
