"""Tests for PriceCache."""

from app.market.cache import PriceCache


class TestPriceCache:
    """Unit tests for the PriceCache."""

    def test_update_and_get(self):
        """Test updating and getting a price."""
        cache = PriceCache()
        update = cache.update("AAPL", 190.50)
        assert update.ticker == "AAPL"
        assert update.price == 190.50
        assert cache.get("AAPL") == update

    def test_first_update_is_flat(self):
        """Test that the first update has flat direction."""
        cache = PriceCache()
        update = cache.update("AAPL", 190.50)
        assert update.direction == "flat"
        assert update.previous_price == 190.50

    def test_direction_up(self):
        """Test price update with upward direction."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        update = cache.update("AAPL", 191.00)
        assert update.direction == "up"
        assert update.change == 1.00

    def test_direction_down(self):
        """Test price update with downward direction."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        update = cache.update("AAPL", 189.00)
        assert update.direction == "down"
        assert update.change == -1.00

    def test_remove(self):
        """Test removing a ticker from cache."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        cache.remove("AAPL")
        assert cache.get("AAPL") is None

    def test_remove_nonexistent(self):
        """Test removing a ticker that doesn't exist."""
        cache = PriceCache()
        cache.remove("AAPL")  # Should not raise

    def test_get_all(self):
        """Test getting all prices."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        cache.update("GOOGL", 175.00)
        all_prices = cache.get_all()
        assert set(all_prices.keys()) == {"AAPL", "GOOGL"}

    def test_version_increments(self):
        """Test that version counter increments."""
        cache = PriceCache()
        v0 = cache.version
        cache.update("AAPL", 190.00)
        assert cache.version == v0 + 1
        cache.update("AAPL", 191.00)
        assert cache.version == v0 + 2

    def test_get_price_convenience(self):
        """Test the convenience get_price method."""
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        assert cache.get_price("AAPL") == 190.50
        assert cache.get_price("NOPE") is None

    def test_len(self):
        """Test __len__ method."""
        cache = PriceCache()
        assert len(cache) == 0
        cache.update("AAPL", 190.00)
        assert len(cache) == 1
        cache.update("GOOGL", 175.00)
        assert len(cache) == 2

    def test_contains(self):
        """Test __contains__ method."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        assert "AAPL" in cache
        assert "GOOGL" not in cache

    def test_custom_timestamp(self):
        """Test updating with a custom timestamp."""
        cache = PriceCache()
        custom_ts = 1234567890.0
        update = cache.update("AAPL", 190.50, timestamp=custom_ts)
        assert update.timestamp == custom_ts

    def test_price_rounding(self):
        """Test that prices are rounded to 2 decimal places."""
        cache = PriceCache()
        update = cache.update("AAPL", 190.12345)
        assert update.price == 190.12


class TestReferenceAndVersion:
    """reference_price keep-prior semantics and version bumps on removal."""

    def test_reference_kept_across_updates(self):
        cache = PriceCache()
        cache.update("AAPL", 190.004, reference_price=189.1)
        u = cache.update("AAPL", 190.52)
        assert (u.previous_price, u.direction, u.reference_price) == (190.0, "up", 189.1)

    def test_reference_can_be_replaced(self):
        cache = PriceCache()
        cache.update("AAPL", 1.0, reference_price=1.0)
        assert cache.update("AAPL", 2.0, reference_price=1.5).reference_price == 1.5

    def test_reference_rounded_and_none_by_default(self):
        cache = PriceCache()
        assert cache.update("A", 1.0).reference_price is None
        assert cache.update("B", 1.0, reference_price=1.23456).reference_price == 1.23

    def test_remove_bumps_version_only_when_present(self):
        cache = PriceCache()
        cache.update("AAPL", 1.0)
        v = cache.version
        cache.remove("AAPL")
        assert cache.version == v + 1
        cache.remove("AAPL")
        assert cache.version == v + 1

    def test_removed_ticker_starts_fresh(self):
        cache = PriceCache()
        cache.update("AAPL", 1.0, reference_price=1.0)
        cache.remove("AAPL")
        u = cache.update("AAPL", 5.0)
        assert u.previous_price == 5.0 and u.reference_price is None

    def test_concurrent_writers_lose_no_updates(self):
        from concurrent.futures import ThreadPoolExecutor

        cache = PriceCache()

        def write(i):
            for j in range(500):
                cache.update(f"T{i}", float(j + 1))

        with ThreadPoolExecutor(8) as pool:
            list(pool.map(write, range(8)))
        assert cache.version == 8 * 500 and len(cache) == 8
