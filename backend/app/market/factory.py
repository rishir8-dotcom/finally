"""Select the market data source from the environment.

| Env var                 | Default | Effect                                              |
|-------------------------|---------|-----------------------------------------------------|
| MASSIVE_API_KEY         | empty   | set → Massive; empty/whitespace → simulator         |
| MASSIVE_POLL_INTERVAL   | 15      | snapshot-mode seconds between polls (floor 2)       |
| MASSIVE_EOD_REFRESH     | 3600    | EOD-mode seconds between refreshes (floor 60)       |
| MASSIVE_REALTIME        | false   | badge says LIVE instead of DELAYED (Advanced plan)  |

Returns an *unstarted* source and does no I/O; tier detection happens in start().
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping

from .cache import PriceCache
from .interface import MarketDataSource
from .massive_client import MassiveDataSource
from .simulator import SimulatorDataSource

logger = logging.getLogger(__name__)


def _env_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        logger.warning("Ignoring %s=%r (not a number); using %s", name, raw, default)
        return default


def create_market_data_source(
    price_cache: PriceCache,
    env: Mapping[str, str] | None = None,
    *,
    initial_prices: Mapping[str, float] | None = None,
) -> MarketDataSource:
    env = os.environ if env is None else env
    key = env.get("MASSIVE_API_KEY", "").strip()
    if key:
        logger.info("Market data source: Massive API")
        return MassiveDataSource(
            api_key=key,
            price_cache=price_cache,
            poll_interval=max(2.0, _env_float(env, "MASSIVE_POLL_INTERVAL", 15.0)),
            eod_refresh=max(60.0, _env_float(env, "MASSIVE_EOD_REFRESH", 3600.0)),
            realtime=env.get("MASSIVE_REALTIME", "").strip().lower() in {"1", "true", "yes"},
        )
    logger.info("Market data source: GBM simulator")
    return SimulatorDataSource(price_cache=price_cache, initial_prices=initial_prices)
