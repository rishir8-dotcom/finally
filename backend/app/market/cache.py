"""Thread-safe in-memory price cache — the only meeting point of producers and consumers."""

from __future__ import annotations

import time
from threading import Lock

from .models import PriceUpdate


class PriceCache:
    """Latest price per ticker.

    Writers: exactly one MarketDataSource. Readers: SSE, portfolio valuation,
    trade fills, LLM context. Every method is a few dict ops under one lock;
    none can block on I/O or raise for a missing ticker.

    The cache rounds prices to 2dp (producers don't). `update()` without a
    `reference_price` keeps the prior entry's reference. `version` bumps on every
    update and on every effective `remove()` so SSE streams notice removals.
    """

    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()
        self._version = 0

    def update(
        self,
        ticker: str,
        price: float,
        *,
        timestamp: float | None = None,
        reference_price: float | None = None,
    ) -> PriceUpdate:
        with self._lock:
            prev = self._prices.get(ticker)
            ref = (
                reference_price
                if reference_price is not None
                else (prev.reference_price if prev else None)
            )
            update = PriceUpdate(
                ticker=ticker,
                price=round(price, 2),
                previous_price=prev.price if prev else round(price, 2),
                timestamp=timestamp if timestamp is not None else time.time(),
                reference_price=round(ref, 2) if ref is not None else None,
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None:
        with self._lock:
            return self._prices.get(ticker)

    def get_price(self, ticker: str) -> float | None:
        update = self.get(ticker)
        return update.price if update else None

    def get_all(self) -> dict[str, PriceUpdate]:
        with self._lock:
            return dict(self._prices)

    def remove(self, ticker: str) -> None:
        with self._lock:
            if self._prices.pop(ticker, None) is not None:
                self._version += 1

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def __len__(self) -> int:
        with self._lock:
            return len(self._prices)

    def __contains__(self, ticker: object) -> bool:
        with self._lock:
            return ticker in self._prices
