"""Integration tests for SimulatorDataSource."""

import asyncio

from app.market.cache import PriceCache
from app.market.seed_prices import seed_price_for
from app.market.simulator import GBMSimulator, SimulatorDataSource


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

    async def test_task_stays_alive_across_ticks(self):
        """The background task keeps running (failure resilience: test_loop_survives_a_failing_step)."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.01)
        await source.start(["AAPL"])
        await asyncio.sleep(0.05)
        assert source._task is not None and not source._task.done()
        await source.stop()
        assert source._task is None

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

    async def test_custom_event_probability_reaches_the_model(self):
        """event_probability=1.0 is forwarded: every tick is a 2-5% shock."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=10, event_probability=1.0)
        await source.start(["AAPL"])
        before = source._sim._prices["AAPL"]
        source._sim.step()
        assert 0.019 < abs(source._sim._prices["AAPL"] / before - 1) < 0.051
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


async def test_readd_resumes_price_and_reference():
    """Review §4.5: remove + re-add continues the path instead of snapping to the seed."""
    cache = PriceCache()
    src = SimulatorDataSource(cache, update_interval=10, seed=3)
    await src.start(["AAPL", "MSFT"])
    for _ in range(200):
        for t, p in src._sim.step().items():
            cache.update(t, p)
    drifted = cache.get_price("AAPL")
    assert drifted != 190.0
    await src.remove_ticker("AAPL")
    assert "AAPL" not in cache
    await src.add_ticker("aapl")
    u = cache.get("AAPL")
    assert u.price == drifted  # no jump back to $190
    assert u.reference_price == 190.0  # still the session open, so daily change % holds
    await src.stop()


async def test_start_rebuilds_cholesky_once(monkeypatch):
    """Review §4.7f: start() batch-adds; one O(n^3) rebuild instead of one per ticker."""
    src = SimulatorDataSource(PriceCache(), update_interval=10)
    calls = {"n": 0}
    real = src._sim._rebuild_cholesky

    def counting():
        calls["n"] += 1
        real()

    monkeypatch.setattr(src._sim, "_rebuild_cholesky", counting)
    await src.start(["AAPL", "GOOGL", "MSFT", "JPM", "V"])
    assert calls["n"] == 1 and src._sim._cholesky is not None
    await src.stop()
