"""Integration tests for SimulatorDataSource."""

import asyncio

import pytest

from app.market.cache import PriceCache
from app.market.seed_prices import seed_price_for
from app.market.simulator import GBMSimulator, SimulatorDataSource


@pytest.mark.asyncio
class TestSimulatorDataSource:
    """Integration tests for the SimulatorDataSource."""

    async def test_start_populates_cache(self):
        """Test that start() immediately populates the cache."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1)
        await source.start(["AAPL", "GOOGL"])

        # Cache should have seed prices immediately (before first loop tick)
        assert cache.get("AAPL") is not None
        assert cache.get("GOOGL") is not None

        await source.stop()

    async def test_prices_update_over_time(self):
        """Test that prices are updated periodically."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.05)
        await source.start(["AAPL"])

        initial_version = cache.version
        await asyncio.sleep(0.3)  # Several update cycles

        # Version should have incremented (prices updated)
        assert cache.version > initial_version

        await source.stop()

    async def test_stop_is_clean(self):
        """Test that stop() is clean and idempotent."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1)
        await source.start(["AAPL"])
        await source.stop()
        # Double stop should not raise
        await source.stop()

    async def test_add_ticker(self):
        """Test adding a ticker dynamically."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1)
        await source.start(["AAPL"])

        await source.add_ticker("TSLA")
        assert "TSLA" in source.get_tickers()
        assert cache.get("TSLA") is not None

        await source.stop()

    async def test_remove_ticker(self):
        """Test removing a ticker."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1)
        await source.start(["AAPL", "TSLA"])

        await source.remove_ticker("TSLA")
        assert "TSLA" not in source.get_tickers()
        assert cache.get("TSLA") is None

        await source.stop()

    async def test_get_tickers(self):
        """Test getting the list of active tickers."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1)
        await source.start(["AAPL", "GOOGL"])

        tickers = source.get_tickers()
        assert set(tickers) == {"AAPL", "GOOGL"}

        await source.stop()

    async def test_empty_start(self):
        """Test starting with no tickers."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1)
        await source.start([])

        assert len(cache) == 0
        assert source.get_tickers() == []

        await source.stop()

    async def test_exception_resilience(self):
        """Test that simulator continues running after errors."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.05)

        # Start with a valid ticker
        await source.start(["AAPL"])

        # Wait for some updates
        await asyncio.sleep(0.15)

        # Task should still be running
        assert source._task is not None
        assert not source._task.done()

        await source.stop()

    async def test_custom_update_interval(self):
        """Test using a custom update interval."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.01)
        await source.start(["AAPL"])

        initial_version = cache.version
        await asyncio.sleep(0.05)  # Should get ~5 updates

        # Should have multiple updates with fast interval
        assert cache.version > initial_version + 2

        await source.stop()

    async def test_custom_event_probability(self):
        """Test creating source with custom event probability."""
        cache = PriceCache()
        # Very high event probability for testing
        source = SimulatorDataSource(price_cache=cache, update_interval=0.1, event_probability=1.0)
        await source.start(["AAPL"])

        # Just verify it starts and stops cleanly
        await asyncio.sleep(0.2)
        await source.stop()


# --- contract details: normalization, reference, determinism, status ---------------


async def test_start_normalizes_and_sets_reference():
    cache = PriceCache()
    src = SimulatorDataSource(cache, seed=42, initial_prices={"AAPL": 201.37})
    await src.start(["aapl ", "pypl"])
    assert src.get_tickers() == ["AAPL", "PYPL"]
    aapl = cache.get("AAPL")
    assert aapl.price == 201.37 and aapl.reference_price == 201.37 and aapl.day_change == 0.0
    assert cache.get("PYPL").price == seed_price_for("PYPL")
    await src.stop()


async def test_reference_survives_ticks():
    cache = PriceCache()
    src = SimulatorDataSource(cache, update_interval=0.01, seed=1)
    await src.start(["AAPL"])
    await asyncio.sleep(0.08)
    u = cache.get("AAPL")
    assert u.reference_price == 190.0 and u.day_change_percent is not None
    await src.stop()


async def test_add_ticker_prices_immediately_with_reference():
    cache = PriceCache()
    src = SimulatorDataSource(cache)
    await src.add_ticker(" nvda")  # works before start() too
    assert cache.get("NVDA").reference_price == 800.0
    await src.stop()


async def test_same_seed_same_prices():
    async def run():
        cache = PriceCache()
        src = SimulatorDataSource(cache, update_interval=10, seed=9)
        await src.start(["AAPL", "TSLA"])
        out = [src._sim.step() for _ in range(20)]
        await src.stop()
        return out

    assert await run() == await run()


async def test_status_and_last_update():
    cache = PriceCache()
    src = SimulatorDataSource(cache)
    assert src.status().last_update is None
    await src.start(["AAPL"])
    st = src.status()
    assert (st.source, st.mode, st.healthy) == ("simulator", "simulated", True)
    assert st.last_update is not None
    await src.stop()


async def test_loop_survives_a_failing_step(monkeypatch):
    cache = PriceCache()
    src = SimulatorDataSource(cache, update_interval=0.01, seed=1)
    real_step = src._sim.step
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return real_step()

    monkeypatch.setattr(src._sim, "step", flaky)
    await src.start(["AAPL"])
    v = cache.version
    await asyncio.sleep(0.08)
    assert calls["n"] > 2 and cache.version > v and not src._task.done()
    await src.stop()


def test_dt_scales_with_update_interval():
    src = SimulatorDataSource(PriceCache(), update_interval=1.0)
    assert src._sim._dt == 1.0 / GBMSimulator.TRADING_SECONDS_PER_YEAR
