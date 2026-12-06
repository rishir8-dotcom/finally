"""Static-price market source for deterministic app tests (no background ticks)."""

from __future__ import annotations

from app.market import MarketDataSource, PriceCache, SourceStatus, is_well_formed, normalize_ticker


class StaticSource(MarketDataSource):
    """Prices every added ticker at `prices.get(t, 100.0)` once; never moves them."""

    def __init__(self, cache: PriceCache, prices: dict[str, float] | None = None,
                 unpriceable: set[str] | None = None) -> None:
        self.cache = cache
        self.prices = prices or {}
        self.unpriceable = unpriceable or set()
        self._tickers: set[str] = set()

    async def start(self, tickers) -> None:
        for t in tickers:
            await self.add_ticker(t)

    async def stop(self) -> None:
        pass

    async def add_ticker(self, ticker: str) -> None:
        t = normalize_ticker(ticker)
        self._tickers.add(t)
        if t not in self.unpriceable and t not in self.cache:
            self.cache.update(t, self.prices.get(t, 100.0))

    async def remove_ticker(self, ticker: str) -> None:
        t = normalize_ticker(ticker)
        self._tickers.discard(t)
        self.cache.remove(t)

    def get_tickers(self) -> list[str]:
        return sorted(self._tickers)

    def status(self) -> SourceStatus:
        return SourceStatus("simulator", "simulated", True, None, "")

    async def validate_ticker(self, ticker: str) -> bool:
        return is_well_formed(ticker) and normalize_ticker(ticker) != "FAKE"
