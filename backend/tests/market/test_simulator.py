"""Tests for GBMSimulator."""

import math
import subprocess
import sys

import numpy as np

from app.market.seed_prices import (
    CROSS_GROUP_CORR,
    INTRA_GROUP_CORR,
    SEED_PRICES,
    seed_price_for,
)
from app.market.simulator import GBMSimulator


class TestGBMSimulator:
    """Unit tests for the GBM price simulator."""

    def test_step_returns_all_tickers(self):
        """Test that step() returns prices for all tickers."""
        sim = GBMSimulator(tickers=["AAPL", "GOOGL"])
        result = sim.step()
        assert set(result.keys()) == {"AAPL", "GOOGL"}

    def test_prices_are_positive(self):
        """GBM prices can never go negative (exp() is always positive)."""
        sim = GBMSimulator(tickers=["AAPL"])
        for _ in range(10_000):
            prices = sim.step()
            assert prices["AAPL"] > 0

    def test_initial_prices_match_seeds(self):
        """Test that initial prices match seed prices."""
        sim = GBMSimulator(tickers=["AAPL"])
        # Before any step, price should be the seed price
        assert sim.get_price("AAPL") == SEED_PRICES["AAPL"]

    def test_add_ticker(self):
        """Test adding a ticker dynamically."""
        sim = GBMSimulator(tickers=["AAPL"])
        sim.add_ticker("TSLA")
        result = sim.step()
        assert "TSLA" in result

    def test_remove_ticker(self):
        """Test removing a ticker."""
        sim = GBMSimulator(tickers=["AAPL", "GOOGL"])
        sim.remove_ticker("GOOGL")
        result = sim.step()
        assert "GOOGL" not in result
        assert "AAPL" in result

    def test_add_duplicate_is_noop(self):
        """Test that adding a duplicate ticker is a no-op."""
        sim = GBMSimulator(tickers=["AAPL"])
        sim.add_ticker("AAPL")
        assert len(sim._tickers) == 1

    def test_remove_nonexistent_is_noop(self):
        """Test that removing a non-existent ticker is a no-op."""
        sim = GBMSimulator(tickers=["AAPL"])
        sim.remove_ticker("NOPE")  # Should not raise

    def test_unknown_ticker_gets_derived_seed_price(self):
        """Test that unknown tickers get a deterministic seed price in range."""
        sim = GBMSimulator(tickers=["ZZZZ"])
        price = sim.get_price("ZZZZ")
        assert price is not None
        assert 50.0 <= price <= 300.0

    def test_empty_step(self):
        """Test stepping with no tickers."""
        sim = GBMSimulator(tickers=[])
        result = sim.step()
        assert result == {}

    def test_prices_change_over_time(self):
        """After many steps, prices should have drifted from their seeds."""
        sim = GBMSimulator(tickers=["AAPL"])
        initial_price = sim.get_price("AAPL")

        for _ in range(1000):
            sim.step()

        final_price = sim.get_price("AAPL")
        # Price should have changed (extremely unlikely to be exactly the seed)
        assert final_price != initial_price

    def test_cholesky_rebuilds_on_add(self):
        """Test that Cholesky matrix is rebuilt when tickers are added."""
        sim = GBMSimulator(tickers=["AAPL"])
        assert sim._cholesky is None  # Only 1 ticker, no correlation matrix
        sim.add_ticker("GOOGL")
        assert sim._cholesky is not None  # Now 2 tickers, matrix exists

    def test_cholesky_none_with_one_ticker(self):
        """Test that Cholesky is None with only one ticker."""
        sim = GBMSimulator(tickers=["AAPL"])
        assert sim._cholesky is None

    def test_get_price_returns_none_for_unknown(self):
        """Test that get_price returns None for unknown ticker."""
        sim = GBMSimulator(tickers=["AAPL"])
        assert sim.get_price("UNKNOWN") is None

    def test_pairwise_correlation_tech_stocks(self):
        """Test that tech stocks have high correlation."""
        corr = GBMSimulator._pairwise_correlation("AAPL", "GOOGL")
        assert corr == 0.6

    def test_pairwise_correlation_finance_stocks(self):
        """Test that finance stocks have moderate correlation."""
        corr = GBMSimulator._pairwise_correlation("JPM", "V")
        assert corr == 0.5

    def test_pairwise_correlation_tsla(self):
        """Test that TSLA has lower correlation with everything."""
        corr = GBMSimulator._pairwise_correlation("TSLA", "AAPL")
        assert corr == 0.3
        corr = GBMSimulator._pairwise_correlation("TSLA", "JPM")
        assert corr == 0.3

    def test_pairwise_correlation_cross_sector(self):
        """Test cross-sector correlation."""
        corr = GBMSimulator._pairwise_correlation("AAPL", "JPM")
        assert corr == 0.3

    def test_default_dt_is_reasonable(self):
        """Test that default dt is a reasonable small value."""
        assert 0 < GBMSimulator.DEFAULT_DT < 0.0001

    def test_prices_rounded_to_two_decimals(self):
        """Test that prices are rounded to 2 decimal places."""
        sim = GBMSimulator(tickers=["AAPL"])
        result = sim.step()
        price_str = str(result["AAPL"])
        # Check that we have at most 2 decimal places
        if "." in price_str:
            decimal_part = price_str.split(".")[1]
            assert len(decimal_part) <= 2


# --- statistical and determinism properties (MARKET_SIMULATOR.md §8) ---------------


def test_sigma_calibration():
    sim = GBMSimulator(["AAPL"], event_probability=0.0, rng=np.random.default_rng(7))
    prices = [sim._prices["AAPL"]]
    for _ in range(20_000):
        sim.step()
        prices.append(sim._prices["AAPL"])
    r = np.diff(np.log(prices))
    assert abs(r.std() / math.sqrt(sim._dt) - 0.22) / 0.22 < 0.10


def test_correlation_structure():
    tick = ["AAPL", "MSFT", "JPM", "V", "TSLA"]
    sim = GBMSimulator(tick, event_probability=0.0, rng=np.random.default_rng(3))
    hist = {t: [sim._prices[t]] for t in tick}
    for _ in range(20_000):
        sim.step()
        for t in tick:
            hist[t].append(sim._prices[t])
    r = {t: np.diff(np.log(hist[t])) for t in tick}

    def rho(a, b):
        return np.corrcoef(r[a], r[b])[0, 1]

    assert abs(rho("AAPL", "MSFT") - INTRA_GROUP_CORR["tech"]) < 0.05
    assert abs(rho("JPM", "V") - INTRA_GROUP_CORR["finance"]) < 0.05
    assert abs(rho("TSLA", "AAPL") - CROSS_GROUP_CORR) < 0.05


def test_positive_definite_for_random_mixes():
    rng = np.random.default_rng(0)
    pool = list(SEED_PRICES) + [f"U{i}" for i in range(60)]
    for _ in range(200):
        tick = list(rng.choice(pool, size=rng.integers(2, 61), replace=False))
        sim = GBMSimulator(tick)
        assert sim._cholesky is not None
        chol = sim._cholesky
        assert np.linalg.eigvalsh(chol @ chol.T).min() >= 0.39


def test_cholesky_failure_falls_back_to_independent(monkeypatch):
    def boom(_):
        raise np.linalg.LinAlgError("not PD")

    monkeypatch.setattr(np.linalg, "cholesky", boom)
    sim = GBMSimulator(["AAPL", "MSFT"])
    assert sim._cholesky is None
    assert set(sim.step()) == {"AAPL", "MSFT"}


def test_same_seed_same_path():
    a = GBMSimulator(["AAPL", "TSLA"], rng=np.random.default_rng(5))
    b = GBMSimulator(["AAPL", "TSLA"], rng=np.random.default_rng(5))
    assert [a.step() for _ in range(100)] == [b.step() for _ in range(100)]


def test_seed_price_stable_across_processes():
    code = "from app.market.seed_prices import seed_price_for; print(seed_price_for('PYPL'))"
    outs = {subprocess.check_output([sys.executable, "-c", code], text=True) for _ in range(2)}
    assert len(outs) == 1 and 50 <= seed_price_for("PYPL") < 300
    assert float(outs.pop()) == seed_price_for("PYPL")


def test_initial_prices_override_only_given():
    sim = GBMSimulator(["AAPL", "MSFT"], initial_prices={"aapl": 201.0, "MSFT": 0})
    assert sim.get_price("AAPL") == 201.0 and sim.get_price("MSFT") == SEED_PRICES["MSFT"]


def test_tickers_normalized():
    sim = GBMSimulator([" aapl", "AAPL"])
    sim.add_ticker("msft ")
    assert sim.get_tickers() == ["AAPL", "MSFT"]
    sim.remove_ticker(" Msft")
    assert sim.get_tickers() == ["AAPL"]


def test_state_keeps_full_precision():
    sim = GBMSimulator(["AAPL"], rng=np.random.default_rng(2))
    out = sim.step()
    assert out["AAPL"] == round(sim._prices["AAPL"], 2)
    assert sim._prices["AAPL"] != out["AAPL"]  # internal state not rounded


def test_shock_every_tick_when_probability_one():
    sim = GBMSimulator(["V"], event_probability=1.0, rng=np.random.default_rng(1))
    before = sim._prices["V"]
    sim.step()
    assert 0.019 < abs(sim._prices["V"] / before - 1) < 0.051


def test_no_shocks_when_probability_zero():
    sim = GBMSimulator(["TSLA"], event_probability=0.0, rng=np.random.default_rng(1))
    for _ in range(1000):
        before = sim._prices["TSLA"]
        sim.step()
        assert abs(sim._prices["TSLA"] / before - 1) < 0.01


def test_readd_resumes_last_price_over_initial_and_seed():
    sim = GBMSimulator(["AAPL"], initial_prices={"AAPL": 201.0}, rng=np.random.default_rng(4))
    for _ in range(100):
        sim.step()
    last = sim._prices["AAPL"]
    sim.remove_ticker("AAPL")
    sim.add_ticker("AAPL")
    assert sim._prices["AAPL"] == last  # not 201.0 (initial) and not 190.0 (seed)


def test_add_tickers_batches_and_is_idempotent():
    sim = GBMSimulator(["AAPL"])
    sim.add_tickers(["msft", "AAPL", "JPM", " msft"])
    assert sim.get_tickers() == ["AAPL", "JPM", "MSFT"]
    assert sim._cholesky.shape == (3, 3)
