"""Tests for PriceUpdate dataclass."""

import pytest

from app.market.models import PriceUpdate, round_price


class TestPriceUpdate:
    """Unit tests for the PriceUpdate model."""

    def test_price_update_creation(self):
        """Test basic PriceUpdate creation."""
        update = PriceUpdate(
            ticker="AAPL", price=190.50, previous_price=190.00, timestamp=1234567890.0
        )
        assert update.ticker == "AAPL"
        assert update.price == 190.50
        assert update.previous_price == 190.00
        assert update.timestamp == 1234567890.0

    def test_change_calculation(self):
        """Test price change calculation."""
        update = PriceUpdate(
            ticker="AAPL", price=190.50, previous_price=190.00, timestamp=1234567890.0
        )
        assert update.change == 0.50

    def test_change_negative(self):
        """Test negative price change."""
        update = PriceUpdate(
            ticker="AAPL", price=189.50, previous_price=190.00, timestamp=1234567890.0
        )
        assert update.change == -0.50

    def test_change_percent_up(self):
        """Test percentage change calculation (up)."""
        update = PriceUpdate(
            ticker="AAPL", price=190.00, previous_price=100.00, timestamp=1234567890.0
        )
        assert update.change_percent == 90.0

    def test_change_percent_down(self):
        """Test percentage change calculation (down)."""
        update = PriceUpdate(
            ticker="AAPL", price=100.00, previous_price=200.00, timestamp=1234567890.0
        )
        assert update.change_percent == -50.0

    def test_change_percent_zero_previous(self):
        """Test percentage change with zero previous price."""
        update = PriceUpdate(
            ticker="AAPL", price=100.00, previous_price=0.00, timestamp=1234567890.0
        )
        assert update.change_percent == 0.0

    def test_direction_up(self):
        """Test direction calculation (up)."""
        update = PriceUpdate(
            ticker="AAPL", price=191.00, previous_price=190.00, timestamp=1234567890.0
        )
        assert update.direction == "up"

    def test_direction_down(self):
        """Test direction calculation (down)."""
        update = PriceUpdate(
            ticker="AAPL", price=189.00, previous_price=190.00, timestamp=1234567890.0
        )
        assert update.direction == "down"

    def test_direction_flat(self):
        """Test direction calculation (flat)."""
        update = PriceUpdate(
            ticker="AAPL", price=190.00, previous_price=190.00, timestamp=1234567890.0
        )
        assert update.direction == "flat"

    def test_to_dict(self):
        """Test serialization to dictionary."""
        update = PriceUpdate(
            ticker="AAPL", price=190.50, previous_price=190.00, timestamp=1234567890.0
        )
        result = update.to_dict()

        assert result["ticker"] == "AAPL"
        assert result["price"] == 190.50
        assert result["previous_price"] == 190.00
        assert result["timestamp"] == 1234567890.0
        assert result["change"] == 0.50
        assert result["change_percent"] == 0.2632  # (0.50 / 190.00) * 100
        assert result["direction"] == "up"

    def test_immutability(self):
        """Test that PriceUpdate is immutable."""
        update = PriceUpdate(
            ticker="AAPL", price=190.50, previous_price=190.00, timestamp=1234567890.0
        )

        with pytest.raises(AttributeError):
            update.price = 200.00  # Should raise error


class TestReferencePrice:
    """Daily change vs. the previous session close (reference_price)."""

    def test_day_change_from_reference(self):
        u = PriceUpdate("AAPL", 190.52, 190.49, 1764331200.5, reference_price=189.10)
        assert (u.direction, u.change, u.day_change, u.day_change_percent) == (
            "up",
            0.03,
            1.42,
            0.75,
        )

    def test_day_change_none_without_reference(self):
        u = PriceUpdate("PYPL", 64.10, 64.10)
        assert u.day_change is None and u.day_change_percent is None

    def test_day_change_none_for_zero_reference(self):
        u = PriceUpdate("X", 1.0, 1.0, reference_price=0.0)
        assert u.day_change is None and u.day_change_percent is None

    def test_to_dict_includes_reference_fields(self):
        d = PriceUpdate("AAPL", 110.0, 100.0, 1.0, reference_price=100.0).to_dict()
        assert d["reference_price"] == 100.0
        assert d["day_change"] == 10.0 and d["day_change_percent"] == 10.0

    def test_default_timestamp_is_now(self):
        import time

        before = time.time()
        u = PriceUpdate("A", 1.0, 1.0)
        assert before <= u.timestamp <= time.time()


@pytest.mark.parametrize(
    "raw,expected",
    [
        (190.126, 190.13),
        (1.0, 1.0),
        (0.99996, 1.0),
        (0.123456, 0.1235),
        (0.004, 0.004),
        (0.0000123456, 0.00001235),
    ],
)
def test_round_price(raw, expected):
    assert round_price(raw) == expected


@pytest.mark.parametrize("bad", [0, -0.01, float("nan"), float("-inf"), "190", None])
def test_round_price_rejects_unpriceable(bad):
    with pytest.raises(ValueError):
        round_price(bad)
