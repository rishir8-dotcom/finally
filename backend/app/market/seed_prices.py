"""Tuning tables for the market simulator. Math lives in simulator.py."""

from __future__ import annotations

import zlib

SEED_PRICES: dict[str, float] = {
    "AAPL": 190.00,
    "GOOGL": 175.00,
    "MSFT": 420.00,
    "AMZN": 185.00,
    "TSLA": 250.00,
    "NVDA": 800.00,
    "META": 500.00,
    "JPM": 195.00,
    "V": 280.00,
    "NFLX": 600.00,
}

# sigma = annualized volatility (the main visual dial); mu = annualized drift
TICKER_PARAMS: dict[str, dict[str, float]] = {
    "AAPL": {"sigma": 0.22, "mu": 0.05},
    "GOOGL": {"sigma": 0.25, "mu": 0.05},
    "MSFT": {"sigma": 0.20, "mu": 0.05},
    "AMZN": {"sigma": 0.28, "mu": 0.05},
    "TSLA": {"sigma": 0.50, "mu": 0.03},
    "NVDA": {"sigma": 0.40, "mu": 0.08},
    "META": {"sigma": 0.30, "mu": 0.05},
    "JPM": {"sigma": 0.18, "mu": 0.04},
    "V": {"sigma": 0.17, "mu": 0.04},
    "NFLX": {"sigma": 0.35, "mu": 0.05},
}
DEFAULT_PARAMS: dict[str, float] = {"sigma": 0.25, "mu": 0.05}

# Each ticker in at most one group. TSLA intentionally ungrouped ("does its own thing").
CORRELATION_GROUPS: dict[str, frozenset[str]] = {
    "tech": frozenset({"AAPL", "GOOGL", "MSFT", "AMZN", "META", "NVDA", "NFLX"}),
    "finance": frozenset({"JPM", "V"}),
}
INTRA_GROUP_CORR: dict[str, float] = {"tech": 0.6, "finance": 0.5}
CROSS_GROUP_CORR = 0.3  # any pair not in the same group, incl. unknown tickers

# Invariant (keeps the correlation matrix positive definite for ANY ticker mix):
assert 0.0 <= CROSS_GROUP_CORR <= min(INTRA_GROUP_CORR.values()) < 1.0
assert sum(len(g) for g in CORRELATION_GROUPS.values()) == len(
    frozenset().union(*CORRELATION_GROUPS.values())
), "a ticker may belong to at most one correlation group"

_GROUP_OF: dict[str, str] = {t: g for g, members in CORRELATION_GROUPS.items() for t in members}


def group_of(ticker: str) -> str | None:
    return _GROUP_OF.get(ticker)


def params_for(ticker: str) -> dict[str, float]:
    return dict(TICKER_PARAMS.get(ticker, DEFAULT_PARAMS))


def seed_price_for(ticker: str) -> float:
    """Known seed, else a price derived from the symbol: stable across processes."""
    if ticker in SEED_PRICES:
        return SEED_PRICES[ticker]
    # crc32 is stable across runs (builtin hash() is salted per process)
    return round(50.0 + (zlib.crc32(ticker.encode()) % 25_000) / 100, 2)  # $50.00–$299.99
