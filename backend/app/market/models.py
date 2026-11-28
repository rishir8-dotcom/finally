"""Data models for market data."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Literal

Direction = Literal["up", "down", "flat"]


def round_price(price: float) -> float:
    """Cents at $1 and above; 4 significant figures below $1.

    Plain 2dp rounding turns a $0.004 stock into $0.00 (a free fill) and a
    $0.0149 one into $0.01 (a 33% error). Raises ValueError for a price that
    isn't a positive finite number: a price of zero must never reach the cache.
    """
    if not (isinstance(price, int | float) and math.isfinite(price) and price > 0):
        raise ValueError(f"price must be a positive finite number, got {price!r}")
    if price >= 1.0:
        return round(price, 2)
    return float(f"{price:.4g}")


@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of one ticker's price at a point in time.

    Two baselines: `previous_price` is the previous *tick* (drives the flash);
    `reference_price` is the previous session close (drives "daily change %").
    """

    ticker: str
    price: float
    previous_price: float  # previous tick
    timestamp: float = field(default_factory=time.time)  # Unix seconds
    reference_price: float | None = None  # previous session close

    # --- tick-over-tick (drives the green/red flash) ---

    @property
    def change(self) -> float:
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        if self.previous_price == 0:
            return 0.0
        return round((self.price - self.previous_price) / self.previous_price * 100, 4)

    @property
    def direction(self) -> Direction:
        if self.price > self.previous_price:
            return "up"
        if self.price < self.previous_price:
            return "down"
        return "flat"

    # --- vs. previous session close (drives "daily change %") ---

    @property
    def day_change(self) -> float | None:
        if not self.reference_price:
            return None
        return round(self.price - self.reference_price, 4)

    @property
    def day_change_percent(self) -> float | None:
        if not self.reference_price:
            return None
        return round((self.price - self.reference_price) / self.reference_price * 100, 2)

    def to_dict(self) -> dict:
        """JSON-ready; this exact shape goes over SSE and into REST responses."""
        return {
            "ticker": self.ticker,
            "price": self.price,
            "previous_price": self.previous_price,
            "timestamp": self.timestamp,
            "reference_price": self.reference_price,
            "change": self.change,
            "change_percent": self.change_percent,
            "direction": self.direction,
            "day_change": self.day_change,
            "day_change_percent": self.day_change_percent,
        }
