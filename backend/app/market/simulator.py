"""GBM market simulator: pure model (GBMSimulator) + async adapter (SimulatorDataSource)."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Iterable, Mapping

import numpy as np

from .cache import PriceCache
from .interface import MarketDataSource, SourceStatus, normalize_ticker
from .seed_prices import CROSS_GROUP_CORR, INTRA_GROUP_CORR, group_of, params_for, seed_price_for

logger = logging.getLogger(__name__)


class GBMSimulator:
    """Correlated Geometric Brownian Motion over a dynamic ticker set.

        S(t+dt) = S(t) · exp((μ − σ²/2)·dt + σ·√dt·Z),   Z = L·Z_ind,  C = L·Lᵀ

    No asyncio, no cache, no I/O — deterministic given `rng`.
    """

    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600  # 5,896,800
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR  # ≈ 8.48e-8 → sim time == wall time

    def __init__(
        self,
        tickers: Iterable[str] = (),
        *,
        dt: float = DEFAULT_DT,
        event_probability: float = 0.001,
        initial_prices: Mapping[str, float] | None = None,
        rng: np.random.Generator | None = None,
    ) -> None:
        self._dt = dt
        self._sqrt_dt = math.sqrt(dt)
        self._event_prob = event_probability
        self._initial = {
            normalize_ticker(k): v for k, v in (initial_prices or {}).items() if v and v > 0
        }
        self._rng = rng if rng is not None else np.random.default_rng()

        self._tickers: list[str] = []  # insertion order defines matrix rows
        self._prices: dict[str, float] = {}  # FULL precision — never round state
        self._last: dict[str, float] = {}  # outlives removal: re-adding resumes, no jump
        self._params: dict[str, dict[str, float]] = {}
        self._cholesky: np.ndarray | None = None

        for t in tickers:
            self._add_ticker_internal(t)
        self._rebuild_cholesky()

    # --- public ---------------------------------------------------------------

    def step(self) -> dict[str, float]:
        """Advance one tick. Returns {ticker: price rounded to 2dp}. Hot path (every 500ms)."""
        n = len(self._tickers)
        if n == 0:
            return {}
        z = self._rng.standard_normal(n)
        if self._cholesky is not None:
            z = self._cholesky @ z

        out: dict[str, float] = {}
        for i, t in enumerate(self._tickers):
            mu, sigma = self._params[t]["mu"], self._params[t]["sigma"]
            self._prices[t] *= math.exp(
                (mu - 0.5 * sigma * sigma) * self._dt + sigma * self._sqrt_dt * z[i]
            )
            if self._rng.random() < self._event_prob:
                magnitude = self._rng.uniform(0.02, 0.05)
                sign = 1.0 if self._rng.random() < 0.5 else -1.0
                self._prices[t] *= 1.0 + sign * magnitude
                logger.debug("Shock on %s: %+.1f%%", t, sign * magnitude * 100)
            out[t] = round(self._prices[t], 2)
        return out

    def add_ticker(self, ticker: str) -> None:
        self.add_tickers([ticker])

    def add_tickers(self, tickers: Iterable[str]) -> None:
        """Add several tickers with a single O(n³) Cholesky rebuild."""
        before = len(self._tickers)
        for t in tickers:
            self._add_ticker_internal(t)
        if len(self._tickers) != before:
            self._rebuild_cholesky()

    def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if ticker not in self._prices:
            return
        self._tickers.remove(ticker)
        self._last[ticker] = self._prices.pop(ticker)
        del self._params[ticker]
        self._rebuild_cholesky()

    def get_price(self, ticker: str) -> float | None:
        p = self._prices.get(normalize_ticker(ticker))
        return round(p, 2) if p is not None else None

    def get_tickers(self) -> list[str]:
        """Sorted copy (contract). `_tickers` keeps insertion order for the matrix layout."""
        return sorted(self._tickers)

    # --- internals ------------------------------------------------------------

    def _add_ticker_internal(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if not ticker or ticker in self._prices:
            return
        self._tickers.append(ticker)
        # Priority: last price this process saw > initial_prices (restart) > seed
        self._prices[ticker] = (
            self._last.get(ticker) or self._initial.get(ticker) or seed_price_for(ticker)
        )
        self._params[ticker] = params_for(ticker)

    def _rebuild_cholesky(self) -> None:
        """O(n³), only on add/remove; n < 100 so negligible."""
        n = len(self._tickers)
        if n <= 1:
            self._cholesky = None
            return
        corr = np.eye(n)
        for i in range(n):
            for j in range(i + 1, n):
                corr[i, j] = corr[j, i] = self._pairwise_correlation(
                    self._tickers[i], self._tickers[j]
                )
        try:
            self._cholesky = np.linalg.cholesky(corr)
        except np.linalg.LinAlgError:  # unreachable while seed_prices invariant holds
            logger.error("Correlation matrix not positive definite; using independent draws")
            self._cholesky = None

    @staticmethod
    def _pairwise_correlation(a: str, b: str) -> float:
        ga, gb = group_of(a), group_of(b)
        if ga is not None and ga == gb:
            return INTRA_GROUP_CORR[ga]
        return CROSS_GROUP_CORR


class SimulatorDataSource(MarketDataSource):
    """Ticks GBMSimulator every `update_interval` seconds into the PriceCache."""

    def __init__(
        self,
        price_cache: PriceCache,
        update_interval: float = 0.5,
        event_probability: float = 0.001,
        initial_prices: Mapping[str, float] | None = None,
        seed: int | None = None,
        dt: float | None = None,
    ) -> None:
        self._cache = price_cache
        self._interval = update_interval
        # Keep sim time == wall time if someone changes the tick rate
        dt = dt if dt is not None else update_interval / GBMSimulator.TRADING_SECONDS_PER_YEAR
        self._sim = GBMSimulator(
            dt=dt,
            event_probability=event_probability,
            initial_prices=initial_prices,
            rng=np.random.default_rng(seed),
        )
        self._reference: dict[str, float] = {}  # session-open price; survives removal
        self._task: asyncio.Task | None = None
        self._stopped = False
        self._last_update: float | None = None

    async def start(self, tickers: Iterable[str]) -> None:
        wanted = [normalize_ticker(t) for t in tickers if t and t.strip()]
        self._sim.add_tickers(wanted)  # one Cholesky rebuild, not one per ticker
        for t in wanted:
            self._track(t)  # cache populated before we return
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")
        logger.info("Simulator started: %d tickers", len(self._sim.get_tickers()))

    async def stop(self) -> None:
        self._stopped = True
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def add_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if ticker and ticker not in self._sim.get_tickers():
            self._track(ticker)
            logger.info("Simulator: added %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        self._sim.remove_ticker(ticker)  # _reference is kept: a re-add resumes its session
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return self._sim.get_tickers()

    def status(self) -> SourceStatus:
        return SourceStatus("simulator", "simulated", healthy=True, last_update=self._last_update)

    # --- internals ---

    def _track(self, ticker: str) -> None:
        """Add to the model and write the first cache entry, carrying reference_price."""
        if not ticker:
            return
        self._sim.add_ticker(ticker)  # no-op if start() already batch-added it
        price = self._sim.get_price(ticker)
        if price is None or self._stopped:
            return
        ref = self._reference.setdefault(ticker, price)  # session open: first time only
        self._cache.update(ticker, price, reference_price=ref)
        self._last_update = time.time()

    async def _run_loop(self) -> None:
        while True:
            try:
                for ticker, price in self._sim.step().items():
                    self._cache.update(ticker, price)  # reference kept by cache
                self._last_update = time.time()
            except Exception:
                logger.exception("Simulator step failed; continuing")
            await asyncio.sleep(self._interval)
