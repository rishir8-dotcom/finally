"""Abstract interface every market data source implements."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

TICKER_RE = re.compile(r"[A-Z][A-Z0-9.\-]{0,9}")  # AAPL, BRK.B, BF-B


def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()


def is_well_formed(ticker: str) -> bool:
    return TICKER_RE.fullmatch(normalize_ticker(ticker)) is not None


@dataclass(frozen=True)
class SourceStatus:
    source: Literal["simulator", "massive"]
    mode: Literal["simulated", "realtime", "delayed", "eod", "starting"]
    healthy: bool
    last_update: float | None  # Unix seconds of last successful cache write
    detail: str = ""


class MarketDataSource(ABC):
    """Producers push into a PriceCache on their own schedule.

    Nothing downstream asks a source for a price — it reads the cache. App code
    talks to the source only to say *which* tickers to track (set_tickers /
    add_ticker / remove_ticker) and to validate a user-typed symbol.

        source = create_market_data_source(cache)
        await source.start(["AAPL", "GOOGL"])     # cache populated on return
        await source.set_tickers({"AAPL", "PYPL"})
        await source.stop()
    """

    @abstractmethod
    async def start(self, tickers: Iterable[str]) -> None:
        """Normalize; price everything it can *before returning*; launch the task. Once."""

    @abstractmethod
    async def stop(self) -> None:
        """Cancel + await the task. Idempotent; safe without start(). No writes after."""

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Normalize. Idempotent. Price as soon as the source can.

        Does NOT check the symbol: the simulator will happily price "A B". Callers
        adding a user-typed ticker must `await validate_ticker(t)` first.
        """

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Normalize. Idempotent. Must call cache.remove(ticker)."""

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Sorted copy of the tracked set."""

    @abstractmethod
    def status(self) -> SourceStatus:
        """Cheap, synchronous; feeds /api/health and the header badge."""

    async def set_tickers(self, tickers: Iterable[str]) -> None:
        """Reconcile the tracked set to exactly `tickers`."""
        want = {normalize_ticker(t) for t in tickers if t and t.strip()}
        have = set(self.get_tickers())
        for t in sorted(want - have):
            await self.add_ticker(t)
        for t in sorted(have - want):
            await self.remove_ticker(t)

    async def validate_ticker(self, ticker: str) -> bool:
        """Can this source price `ticker`? Never raises. Default: well-formed."""
        return is_well_formed(ticker)
