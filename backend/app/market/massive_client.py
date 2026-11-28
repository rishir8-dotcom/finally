"""Massive (formerly Polygon.io) REST poller for real market data.

Two modes, chosen at start() by probing the snapshot endpoint:

- snapshot: one get_snapshot_all() per poll_interval (paid plans)
- eod:      snapshot is 403 (free plan) → whole-market grouped daily closes,
            refreshed every eod_refresh; the session before supplies reference_price
"""

from __future__ import annotations

import asyncio
import calendar
import json
import logging
import math
import time
from collections import deque
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType

from .cache import PriceCache
from .interface import MarketDataSource, SourceStatus, is_well_formed, normalize_ticker

logger = logging.getLogger(__name__)

ErrorKind = Literal["auth", "entitlement", "rate_limit", "not_found", "transient"]
Row = tuple[float, float | None, float | None]  # (price, unix_seconds, reference_price)

try:
    _NEW_YORK: ZoneInfo | None = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError:  # pragma: no cover - depends on the host's tz database
    _NEW_YORK = None


# --- boundary helpers (pure, unit-testable) -------------------------------------


def to_unix_seconds(raw: int | float | None) -> float | None:
    """Massive mixes ns (SIP times), ms (bars) and s. Normalize by magnitude."""
    if not raw:
        return None
    raw = float(raw)
    if raw >= 1e17:
        return raw / 1e9  # ns
    if raw >= 1e14:
        return raw / 1e6  # µs
    if raw >= 1e11:
        return raw / 1e3  # ms
    return raw  # s


def classify(exc: BaseException) -> ErrorKind:
    """Map a client exception to how the poller should react.

    BadResponse (401/403/404…) carries only the body text, so classify it from the
    parsed body's own fields — never a substring of the whole text, which includes a
    hex request_id that can contain "429" by chance. A 429 never arrives as a
    BadResponse: urllib3 raises MaxRetryError("... too many 429 error responses").
    """
    if isinstance(exc, BadResponse):
        try:
            body = json.loads(str(exc))
        except ValueError:
            body = None
        if not isinstance(body, dict):
            low = str(exc).lower()
            return "rate_limit" if "too many requests" in low else "transient"
        status = str(body.get("status", "")).upper()
        message = f"{body.get('error', '')} {body.get('message', '')}".lower()
        if status == "NOT_AUTHORIZED" or "not entitled" in message:
            return "entitlement"
        if "api key" in message:
            return "auth"
        if status == "NOT_FOUND" or "not found" in message:
            return "not_found"
        if "too many requests" in message or "rate limit" in message:
            return "rate_limit"
        return "transient"
    text = str(exc).lower()
    if "429" in text or "too many requests" in text:
        return "rate_limit"
    return "transient"


def _positive(x) -> float | None:
    return x if isinstance(x, int | float) and math.isfinite(x) and x > 0 else None


def price_from_snapshot(snap) -> Row | None:
    """Best current price from a TickerSnapshot. Never raises.

    Fallback chain: last_trade.price → min.close → day.close → prev_day.close,
    skipping None, 0 (day.c is 0 between ~3:30am ET and the first trade) and any
    other non-positive value, so nothing unpriceable ever reaches the cache.
    """
    prev = snap.prev_day
    ref = _positive(prev.close) if prev is not None else None
    lt = snap.last_trade
    if lt is not None and (price := _positive(lt.price)) is not None:
        return price, to_unix_seconds(lt.sip_timestamp), ref  # sip_timestamp is ns
    for bar in (snap.min, snap.day, prev):
        if bar is not None and (price := _positive(bar.close)) is not None:
            return price, to_unix_seconds(bar.timestamp), ref
    return None


def session_close_ts(session: date) -> float:
    """Unix seconds of 16:00 New York time on `session`, whatever the host time zone.

    `time.mktime` reads a date as *local* midnight, so on a Mac set to New York the
    old `mktime(...) + 21h` landed 5h late (and on the next UTC day).
    """
    if _NEW_YORK is not None:
        return datetime.combine(session, dtime(16, 0), _NEW_YORK).timestamp()
    # No tz database (e.g. a slim image without tzdata): EST approximation, 1h off in summer
    return calendar.timegm(session.timetuple()) + 21 * 3600


# --- the source -------------------------------------------------------------------


class MassiveDataSource(MarketDataSource):
    MAX_BACKOFF = 60.0
    UNHEALTHY_AFTER = 5  # consecutive failures
    EOD_LOOKBACK_DAYS = 5  # covers a holiday next to a weekend
    EOD_SPACING = 13.0  # minimum seconds between EOD-mode passes
    FREE_TIER_PER_MIN = 5  # Basic plan budget; EOD mode paces itself against it

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
        eod_refresh: float = 3600.0,
        realtime: bool = False,
        client: RESTClient | None = None,  # injected in tests
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = max(2.0, poll_interval)
        self._eod_refresh = eod_refresh
        self._realtime = realtime
        self._client = client

        self._tickers: set[str] = set()
        self._mode: Literal["starting", "snapshot", "eod"] = "starting"
        self._delay = self._interval
        self._failures = 0
        self._healthy = True
        self._detail = ""
        self._last_update: float | None = None

        # EOD mode state
        self._session: date | None = None
        self._closes: dict[str, float] = {}  # whole market, latest session
        self._ref_closes: dict[str, float] = {}  # whole market, session before
        self._ref_pending = False
        self._requests: deque[float] = deque(maxlen=32)  # monotonic send times

        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._stopped = False

    # --- lifecycle ------------------------------------------------------------

    async def start(self, tickers: Iterable[str]) -> None:
        self._tickers = {normalize_ticker(t) for t in tickers if t and t.strip()}
        if self._client is None:
            self._client = RESTClient(
                api_key=self._api_key, retries=0, connect_timeout=5.0, read_timeout=10.0
            )
        try:
            await self._poll_snapshot()
            self._mode = "snapshot"
        except Exception as exc:
            kind = classify(exc)
            if kind == "auth":
                self._mark_auth_failed(exc)
                return  # no task: retrying can't fix a bad key
            if kind == "entitlement":
                await self._enter_eod_mode()
            else:
                self._mode = "snapshot"  # loop will retry
                self._on_error(exc)
        self._task = asyncio.create_task(self._run(), name="massive-poller")
        logger.info("Massive source started: mode=%s, %d tickers", self._mode, len(self._tickers))

    async def stop(self) -> None:
        self._stopped = True
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    # --- tracked set ----------------------------------------------------------

    async def add_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if not ticker or ticker in self._tickers:
            return
        self._tickers.add(ticker)
        if self._mode == "eod":
            self._write_eod(ticker)  # instant, zero requests
        elif self._task is not None:
            self._wake.set()  # poll now; timer resets

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        self._tickers.discard(ticker)
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return sorted(self._tickers)

    async def validate_ticker(self, ticker: str) -> bool:
        ticker = normalize_ticker(ticker)
        if not is_well_formed(ticker):
            return False
        if self._mode == "eod":
            return ticker in self._closes if self._closes else True
        if self._client is None or not self._healthy:
            return True  # don't block the user on our outage
        try:
            snap = await asyncio.to_thread(
                self._client.get_snapshot_ticker, SnapshotMarketType.STOCKS, ticker
            )
            return price_from_snapshot(snap) is not None
        except Exception as exc:
            return classify(exc) != "not_found"

    def status(self) -> SourceStatus:
        mode = {
            "snapshot": "realtime" if self._realtime else "delayed",
            "eod": "eod",
            "starting": "starting",
        }[self._mode]
        return SourceStatus("massive", mode, self._healthy, self._last_update, self._detail)

    # --- loop -----------------------------------------------------------------

    async def _run(self) -> None:
        while True:
            await self._sleep_or_wake(self._next_delay())
            try:
                if self._mode == "snapshot":
                    await self._poll_snapshot()
                else:
                    await self._refresh_eod()
                self._on_success()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # the task must never die
                kind = classify(exc)
                if kind == "auth":
                    self._mark_auth_failed(exc)
                    return
                if kind == "entitlement" and self._mode == "snapshot":
                    logger.warning("Snapshot not entitled mid-run; switching to EOD mode")
                    await self._enter_eod_mode()
                    continue
                self._on_error(exc)

    def _next_delay(self) -> float:
        if self._mode == "eod":
            if self._ref_pending or not self._closes:
                # A pass may walk back several days, one request each. Wait for a 429
                # backoff, and for the free-tier minute window to have room for 2 requests.
                backoff = self._delay if self._delay > self._interval else 0.0
                return max(self.EOD_SPACING, backoff, self._budget_wait(slots=2))
            return self._eod_refresh
        return self._delay

    def _note_request(self) -> None:
        """Called (from the worker thread) just before each HTTP request."""
        self._requests.append(time.monotonic())

    def _budget_wait(self, slots: int) -> float:
        """Seconds until the last 60s holds at most FREE_TIER_PER_MIN - slots requests."""
        allowed = self.FREE_TIER_PER_MIN - slots
        now = time.monotonic()
        recent = [t for t in self._requests if now - t < 60.0]
        if len(recent) <= allowed:
            return 0.0
        # the (len - allowed)-th oldest request has to age out of the window
        return recent[len(recent) - allowed - 1] + 60.0 - now

    async def _sleep_or_wake(self, timeout: float) -> None:
        try:
            await asyncio.wait_for(self._wake.wait(), timeout)
        except TimeoutError:
            pass
        self._wake.clear()

    def _on_success(self) -> None:
        self._failures = 0
        self._delay = self._interval
        self._healthy = True
        self._detail = (
            f"EOD close of {self._session.isoformat()}"
            if self._mode == "eod" and self._session
            else ""
        )

    def _on_error(self, exc: BaseException) -> None:
        kind = classify(exc)
        self._failures += 1
        if kind == "rate_limit":
            self._delay = min(self.MAX_BACKOFF, max(self._delay, self._interval) * 2)
            logger.warning("Massive rate-limited; next poll in %.0fs", self._next_delay())
        else:
            self._delay = self._interval
            logger.warning("Massive poll failed (%s): %s", kind, exc)
        if self._failures >= self.UNHEALTHY_AFTER:
            self._healthy = False
            self._detail = f"{self._failures} consecutive failures ({kind})"

    def _mark_auth_failed(self, exc: BaseException) -> None:
        self._healthy = False
        self._detail = "invalid API key"
        logger.error("Massive API key rejected; market data disabled: %s", exc)

    # --- snapshot mode --------------------------------------------------------

    async def _poll_snapshot(self) -> None:
        tickers = self.get_tickers()
        if not tickers:
            return
        rows = await asyncio.to_thread(self._fetch_snapshot_rows, tickers)
        if self._stopped:
            return
        wrote = False
        for ticker, (price, ts, ref) in rows.items():
            if ticker in self._tickers:  # removed mid-flight? drop it
                self._cache.update(ticker, price, timestamp=ts, reference_price=ref)
                wrote = True
        missing = set(tickers) - rows.keys()
        if missing:
            logger.debug("Massive: no price for %s", sorted(missing))
        if wrote:
            self._last_update = time.time()

    def _fetch_snapshot_rows(self, tickers: list[str]) -> dict[str, Row]:
        """Runs in a worker thread: network + parse, so the loop never sees raw models."""
        out: dict[str, Row] = {}
        self._note_request()
        for snap in self._client.get_snapshot_all(SnapshotMarketType.STOCKS, tickers=tickers):
            if snap.ticker and (row := price_from_snapshot(snap)) is not None:
                out[snap.ticker] = row
        return out

    # --- EOD mode -------------------------------------------------------------

    async def _enter_eod_mode(self) -> None:
        self._mode = "eod"
        self._ref_pending = True
        logger.warning("Massive snapshot not entitled (free plan?): using end-of-day closes")
        try:
            await self._load_latest_session()
            self._on_success()
        except Exception as exc:
            self._on_error(exc)  # loop retries after EOD_SPACING

    async def _refresh_eod(self) -> None:
        if not self._closes:
            await self._load_latest_session()
            return
        if self._ref_pending:
            assert self._session is not None
            _, self._ref_closes = await asyncio.to_thread(
                self._latest_session_closes, self._session
            )
            self._ref_pending = False
            for t in self.get_tickers():
                self._write_eod(t)
            return
        # Hourly refresh. If a new session has closed, _load_latest_session rolls the
        # old closes forward as the new reference (no extra request).
        await self._load_latest_session()

    async def _load_latest_session(self) -> None:
        session, closes = await asyncio.to_thread(self._latest_session_closes, date.today())
        if self._session is not None and session != self._session:
            self._ref_closes = self._closes  # yesterday's latest is today's reference
            self._ref_pending = False
        self._session, self._closes = session, closes
        for t in self.get_tickers():
            self._write_eod(t)

    def _latest_session_closes(self, before: date) -> tuple[date, dict[str, float]]:
        """Thread. Walk back from the day before `before` to the latest non-empty session."""
        d = before
        for _ in range(self.EOD_LOOKBACK_DAYS):
            d -= timedelta(days=1)
            self._note_request()
            bars = self._client.get_grouped_daily_aggs(d.isoformat(), adjusted=True)
            closes = {b.ticker: b.close for b in bars if b.ticker and _positive(b.close)}
            if closes:
                return d, closes
        raise LookupError(
            f"no trading session in the {self.EOD_LOOKBACK_DAYS} days before {before}"
        )

    def _write_eod(self, ticker: str) -> None:
        price = self._closes.get(ticker)
        if price is None or self._stopped or ticker not in self._tickers:
            return
        self._cache.update(
            ticker,
            price,
            timestamp=session_close_ts(self._session) if self._session else None,
            reference_price=self._ref_closes.get(ticker),
        )
        self._last_update = time.time()
