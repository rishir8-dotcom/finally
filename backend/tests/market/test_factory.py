"""Tests for market data source factory."""

import os
from unittest.mock import patch

from app.market.cache import PriceCache
from app.market.factory import create_market_data_source
from app.market.massive_client import MassiveDataSource
from app.market.simulator import SimulatorDataSource


class TestFactory:
    """Tests for create_market_data_source factory."""

    def test_creates_simulator_when_no_api_key(self):
        """Test that simulator is created when MASSIVE_API_KEY is not set."""
        cache = PriceCache()

        with patch.dict(os.environ, {}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, SimulatorDataSource)

    def test_creates_simulator_when_api_key_empty(self):
        """Test that simulator is created when MASSIVE_API_KEY is empty."""
        cache = PriceCache()

        with patch.dict(os.environ, {"MASSIVE_API_KEY": ""}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, SimulatorDataSource)

    def test_creates_simulator_when_api_key_whitespace(self):
        """Test that simulator is created when MASSIVE_API_KEY is whitespace."""
        cache = PriceCache()

        with patch.dict(os.environ, {"MASSIVE_API_KEY": "   "}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, SimulatorDataSource)

    def test_creates_massive_when_api_key_set(self):
        """Test that Massive client is created when MASSIVE_API_KEY is set."""
        cache = PriceCache()

        with patch.dict(os.environ, {"MASSIVE_API_KEY": "test-key"}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, MassiveDataSource)

    def test_massive_receives_api_key(self):
        """Test that Massive client receives the API key."""
        cache = PriceCache()

        with patch.dict(os.environ, {"MASSIVE_API_KEY": "test-key-123"}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, MassiveDataSource)
        assert source._api_key == "test-key-123"

    def test_simulator_receives_cache(self):
        """Test that simulator receives the cache reference."""
        cache = PriceCache()

        with patch.dict(os.environ, {}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, SimulatorDataSource)
        assert source._cache is cache

    def test_massive_receives_cache(self):
        """Test that Massive client receives the cache reference."""
        cache = PriceCache()

        with patch.dict(os.environ, {"MASSIVE_API_KEY": "test-key"}, clear=True):
            source = create_market_data_source(cache)

        assert isinstance(source, MassiveDataSource)
        assert source._cache is cache


class TestFactoryEnvInjection:
    """Injected env mapping, tuning vars and initial_prices forwarding."""

    def test_selection_from_injected_env(self):
        c = PriceCache()
        assert isinstance(create_market_data_source(c, {}), SimulatorDataSource)
        assert isinstance(
            create_market_data_source(c, {"MASSIVE_API_KEY": "  "}), SimulatorDataSource
        )
        assert isinstance(create_market_data_source(c, {"MASSIVE_API_KEY": "k"}), MassiveDataSource)

    def test_poll_interval_floor_and_bad_values(self):
        c = PriceCache()
        m = create_market_data_source(c, {"MASSIVE_API_KEY": "k", "MASSIVE_POLL_INTERVAL": "0.5"})
        assert m._interval == 2.0  # floor
        m = create_market_data_source(c, {"MASSIVE_API_KEY": "k", "MASSIVE_POLL_INTERVAL": "abc"})
        assert m._interval == 15.0  # bad value → default
        m = create_market_data_source(c, {"MASSIVE_API_KEY": "k", "MASSIVE_POLL_INTERVAL": "5"})
        assert m._interval == 5.0

    def test_eod_refresh_floor_and_realtime_flag(self):
        c = PriceCache()
        m = create_market_data_source(
            c, {"MASSIVE_API_KEY": "k", "MASSIVE_EOD_REFRESH": "10", "MASSIVE_REALTIME": "True"}
        )
        assert m._eod_refresh == 60.0 and m._realtime is True
        m = create_market_data_source(c, {"MASSIVE_API_KEY": "k"})
        assert m._eod_refresh == 3600.0 and m._realtime is False

    def test_initial_prices_forwarded_to_simulator(self):
        src = create_market_data_source(PriceCache(), {}, initial_prices={"NVDA": 123.45})
        src._sim.add_ticker("NVDA")
        assert src._sim.get_price("NVDA") == 123.45

    def test_factory_does_no_io(self):
        m = create_market_data_source(PriceCache(), {"MASSIVE_API_KEY": "k"})
        assert m._client is None and m._task is None
