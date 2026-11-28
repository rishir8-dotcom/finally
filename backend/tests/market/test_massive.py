"""MassiveDataSource tests — all against real massive models via FakeRESTClient."""

import asyncio
from datetime import date, timedelta

import pytest
from massive.rest.models import TickerSnapshot
from urllib3.exceptions import MaxRetryError

from app.market import PriceCache
from app.market.massive_client import (
    MassiveDataSource,
    classify,
    price_from_snapshot,
    to_unix_seconds,
)

from .fakes import FORBIDDEN, UNAUTHORIZED, FakeRESTClient, snap


def days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


# --- pure helpers -------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (1764331200123456789, 1764331200.123456789),  # ns
        (1764331200123456, 1764331200.123456),  # µs
        (1764331200123, 1764331200.123),  # ms
        (1764331200, 1764331200.0),  # s
        (None, None),
        (0, None),
    ],
)
def test_to_unix_seconds(raw, expected):
    if expected is None:
        assert to_unix_seconds(raw) is None
    else:
        assert to_unix_seconds(raw) == pytest.approx(expected)


def test_price_prefers_last_trade_with_ns_timestamp():
    s = TickerSnapshot.from_dict(snap("AAPL", 190.5, 189.1))
    price, ts, ref = price_from_snapshot(s)
    assert (price, ref) == (190.5, 189.1)
    assert ts == pytest.approx(1764331200.1234568)


def test_price_fallback_chain():
    s = TickerSnapshot.from_dict({"ticker": "X", "day": {"c": 0}, "prevDay": {"c": 50.0, "t": 1}})
    assert price_from_snapshot(s)[0] == 50.0  # day.c == 0 skipped
    s = TickerSnapshot.from_dict({"ticker": "X", "min": {"c": 51.0, "t": 1764331200000}})
    assert price_from_snapshot(s)[:2] == (51.0, 1764331200.0)
    s = TickerSnapshot.from_dict({"ticker": "X", "day": {"c": 52.0, "t": 1764331200000}})
    assert price_from_snapshot(s)[0] == 52.0


def test_price_overnight_equals_reference():
    s = TickerSnapshot.from_dict(
        {"ticker": "MSFT", "day": {"c": 0, "t": 0}, "prevDay": {"c": 421.3, "t": 1764277200000}}
    )
    assert price_from_snapshot(s) == (421.3, 1764277200.0, 421.3)


def test_price_none_when_nothing_usable():
    assert price_from_snapshot(TickerSnapshot.from_dict({"ticker": "NOPE"})) is None


def test_classify():
    from massive.exceptions import BadResponse

    assert classify(FORBIDDEN) == "entitlement"
    assert classify(UNAUTHORIZED) == "auth"
    assert classify(BadResponse('{"status":"NOT_FOUND","message":"Ticker not found."}')) == (
        "not_found"
    )
    assert classify(MaxRetryError(None, "/v2", "too many 429 error responses")) == "rate_limit"
    assert classify(TimeoutError("read timed out")) == "transient"
    assert classify(BadResponse("not json at all")) == "transient"


# --- snapshot mode --------------------------------------------------------------


async def test_snapshot_mode_writes_seconds_and_reference():
    cache = PriceCache()
    src = MassiveDataSource(
        "k", cache, client=FakeRESTClient(snapshots={"AAPL": snap("AAPL", 190.5, 189.1)})
    )
    await src.start(["AAPL"])
    u = cache.get("AAPL")
    assert (u.price, u.reference_price, u.day_change_percent) == (190.5, 189.1, 0.74)
    assert u.timestamp == pytest.approx(1764331200.1234568)
    st = src.status()
    assert (st.source, st.mode, st.healthy) == ("massive", "delayed", True)
    assert st.last_update is not None
    await src.stop()


async def test_realtime_flag_changes_mode_label():
    src = MassiveDataSource(
        "k", PriceCache(), realtime=True, client=FakeRESTClient(snapshots={"A": snap("A", 1.0)})
    )
    assert src.status().mode == "starting"
    await src.start(["A"])
    assert src.status().mode == "realtime"
    await src.stop()


async def test_one_request_covers_all_tickers():
    fake = FakeRESTClient(snapshots={t: snap(t, 1.0) for t in ["A", "B", "C"]})
    src = MassiveDataSource("k", PriceCache(), client=fake)
    await src.start(["c", "a", "b"])
    assert fake.calls == [("snapshot_all", ("A", "B", "C"))]
    await src.stop()


async def test_unknown_ticker_absent_others_update():
    cache = PriceCache()
    src = MassiveDataSource(
        "k", cache, client=FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0)})
    )
    await src.start(["AAPL", "ZZZZ"])
    assert "AAPL" in cache and "ZZZZ" not in cache
    await src.stop()


async def test_empty_start_makes_no_request():
    fake = FakeRESTClient()
    src = MassiveDataSource("k", PriceCache(), client=fake)
    await src.start([])
    assert fake.calls == [] and src.status().mode == "delayed"
    await src.stop()


async def test_transient_error_at_start_keeps_snapshot_mode_and_retries():
    fake = FakeRESTClient(snapshot_error=TimeoutError("boom"))
    src = MassiveDataSource("k", PriceCache(), client=fake)
    await src.start(["AAPL"])
    assert src._mode == "snapshot" and src._task is not None and src.status().healthy
    await src.stop()


async def test_add_ticker_wakes_poller():
    cache = PriceCache()
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0), "PYPL": snap("PYPL", 64.0)})
    src = MassiveDataSource("k", cache, poll_interval=60.0, client=fake)
    await src.start(["AAPL"])
    await src.add_ticker("PYPL")
    for _ in range(50):
        if "PYPL" in cache:
            break
        await asyncio.sleep(0.02)
    assert cache.get_price("PYPL") == 64.0  # well before the 60s interval
    await src.stop()


async def test_removal_during_inflight_poll_does_not_resurrect():
    cache = PriceCache()
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0), "MSFT": snap("MSFT", 2.0)})
    src = MassiveDataSource("k", cache, client=fake)
    await src.start(["AAPL", "MSFT"])
    loop = asyncio.get_running_loop()
    real = src._fetch_snapshot_rows

    def slow(tickers):
        rows = real(tickers)
        asyncio.run_coroutine_threadsafe(src.remove_ticker("MSFT"), loop).result()
        return rows

    src._fetch_snapshot_rows = slow
    await src._poll_snapshot()
    assert "MSFT" not in cache and "AAPL" in cache
    await src.stop()


async def test_no_writes_after_stop_even_if_poll_in_flight():
    cache = PriceCache()
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0)})
    src = MassiveDataSource("k", cache, client=fake)
    await src.start(["AAPL"])
    fake.snapshots["AAPL"] = snap("AAPL", 2.0)
    await src.stop()
    await src._poll_snapshot()
    assert cache.get_price("AAPL") == 1.0


# --- errors and health ------------------------------------------------------------


async def test_401_unhealthy_no_task():
    src = MassiveDataSource("bad", PriceCache(), client=FakeRESTClient(snapshot_error=UNAUTHORIZED))
    await src.start(["AAPL"])
    st = src.status()
    assert not st.healthy and st.detail == "invalid API key" and src._task is None
    await src.stop()


async def test_rate_limit_backs_off_caps_and_resets():
    cache = PriceCache()
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 190.0)})
    src = MassiveDataSource("k", cache, poll_interval=2.0, client=fake)
    await src.start(["AAPL"])
    err = MaxRetryError(None, "/v2", "too many 429 error responses")
    delays = []
    for _ in range(7):
        src._on_error(err)
        delays.append(src._next_delay())
    assert delays == [4.0, 8.0, 16.0, 32.0, 60.0, 60.0, 60.0]
    assert cache.get_price("AAPL") == 190.0  # cache keeps last prices
    src._on_success()
    assert src._next_delay() == 2.0
    await src.stop()


async def test_unhealthy_after_five_consecutive_failures_then_recovers():
    src = MassiveDataSource("k", PriceCache(), client=FakeRESTClient())
    for i in range(5):
        assert src.status().healthy, i
        src._on_error(TimeoutError("x"))
    st = src.status()
    assert not st.healthy and "5 consecutive failures (transient)" == st.detail
    src._on_success()
    assert src.status().healthy and src.status().detail == ""


async def test_run_loop_survives_errors_and_resumes():
    cache = PriceCache()
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0)})
    src = MassiveDataSource("k", cache, client=fake)
    src._interval = src._delay = 0.01  # bypass the 2s floor for test speed
    await src.start(["AAPL"])
    fake.snapshot_error = TimeoutError("flaky")
    await asyncio.sleep(0.05)
    assert src._failures >= 1 and not src._task.done()
    fake.snapshot_error = None
    fake.snapshots["AAPL"] = snap("AAPL", 2.0)
    for _ in range(50):
        if cache.get_price("AAPL") == 2.0:
            break
        await asyncio.sleep(0.01)
    assert cache.get_price("AAPL") == 2.0 and src._failures == 0
    await src.stop()


async def test_auth_failure_mid_run_ends_task():
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0)})
    src = MassiveDataSource("k", PriceCache(), client=fake)
    src._interval = src._delay = 0.01
    await src.start(["AAPL"])
    fake.snapshot_error = UNAUTHORIZED
    for _ in range(50):
        if src._task.done():
            break
        await asyncio.sleep(0.01)
    assert src._task.done() and src.status().detail == "invalid API key"
    await src.stop()


async def test_entitlement_mid_run_switches_to_eod():
    fake = FakeRESTClient(
        snapshots={"AAPL": snap("AAPL", 1.0)}, grouped={days_ago(1): [{"T": "AAPL", "c": 5.0}]}
    )
    cache = PriceCache()
    src = MassiveDataSource("k", cache, client=fake)
    src._interval = src._delay = 0.01
    await src.start(["AAPL"])
    fake.snapshot_error = FORBIDDEN
    for _ in range(50):
        if src._mode == "eod":
            break
        await asyncio.sleep(0.01)
    assert src.status().mode == "eod" and cache.get_price("AAPL") == 5.0
    await src.stop()


# --- validate_ticker ----------------------------------------------------------------


async def test_validate_ticker_snapshot_mode():
    fake = FakeRESTClient(snapshots={"AAPL": snap("AAPL", 1.0), "EMPTY": {"ticker": "EMPTY"}})
    src = MassiveDataSource("k", PriceCache(), client=fake)
    await src.start(["AAPL"])
    assert await src.validate_ticker("aapl") is True
    assert await src.validate_ticker("NOPE") is False  # 404 → not_found
    assert await src.validate_ticker("EMPTY") is False  # exists but unpriceable
    assert await src.validate_ticker("not a ticker") is False  # no request made
    fake.snapshot_error = TimeoutError("down")
    assert await src.validate_ticker("ANY") is True  # don't block the user on our outage
    await src.stop()


async def test_validate_ticker_when_unhealthy_skips_request():
    fake = FakeRESTClient(snapshot_error=UNAUTHORIZED)
    src = MassiveDataSource("k", PriceCache(), client=fake)
    await src.start(["AAPL"])
    n = len(fake.calls)
    assert await src.validate_ticker("PYPL") is True and len(fake.calls) == n


# --- EOD mode (free plan) -----------------------------------------------------------


async def test_403_switches_to_eod_and_add_is_instant():
    fake = FakeRESTClient(
        snapshot_error=FORBIDDEN,
        grouped={
            days_ago(1): [{"T": "AAPL", "c": 191.0}, {"T": "PYPL", "c": 64.0}],
            days_ago(2): [{"T": "AAPL", "c": 189.0}, {"T": "PYPL", "c": 63.0}],
        },
    )
    cache = PriceCache()
    src = MassiveDataSource("k", cache, client=fake)
    await src.start(["AAPL"])
    st = src.status()
    assert st.mode == "eod" and cache.get_price("AAPL") == 191.0
    assert st.detail == f"EOD close of {days_ago(1)}"
    assert cache.get("AAPL").reference_price is None  # not yet known
    assert src._next_delay() == src.EOD_SPACING  # reference pass comes soon

    n = len(fake.calls)
    await src.add_ticker("PYPL")
    assert cache.get_price("PYPL") == 64.0 and len(fake.calls) == n  # zero requests
    assert await src.validate_ticker("PYPL") is True
    assert await src.validate_ticker("NOPE") is False
    assert len(fake.calls) == n

    await src._refresh_eod()  # reference pass
    assert cache.get("AAPL").reference_price == 189.0
    assert cache.get("AAPL").day_change == 2.0
    assert src._next_delay() == src._eod_refresh  # steady state: hourly
    await src.stop()


async def test_eod_walk_back_skips_empty_days():
    fake = FakeRESTClient(
        snapshot_error=FORBIDDEN, grouped={days_ago(3): [{"T": "AAPL", "c": 1.0}]}
    )
    cache = PriceCache()
    src = MassiveDataSource("k", cache, client=fake)
    await src.start(["AAPL"])
    grouped = [c for c in fake.calls if c[0] == "grouped"]
    assert grouped == [("grouped", days_ago(i)) for i in (1, 2, 3)]
    assert cache.get_price("AAPL") == 1.0
    await src.stop()


async def test_eod_no_session_found_is_a_soft_error():
    fake = FakeRESTClient(snapshot_error=FORBIDDEN)  # every day empty
    src = MassiveDataSource("k", PriceCache(), client=fake)
    await src.start(["AAPL"])
    assert src.status().mode == "eod" and src._failures == 1
    assert len([c for c in fake.calls if c[0] == "grouped"]) == src.EOD_LOOKBACK_DAYS
    assert src._next_delay() == src.EOD_SPACING  # retry soon
    await src.stop()


async def test_eod_new_session_rolls_reference_forward():
    fake = FakeRESTClient(
        snapshot_error=FORBIDDEN,
        grouped={
            days_ago(2): [{"T": "AAPL", "c": 100.0}],
            days_ago(3): [{"T": "AAPL", "c": 90.0}],
        },
    )
    cache = PriceCache()
    src = MassiveDataSource("k", cache, client=fake)
    await src.start(["AAPL"])
    await src._refresh_eod()  # reference pass
    assert (cache.get_price("AAPL"), cache.get("AAPL").reference_price) == (100.0, 90.0)

    fake.grouped[days_ago(1)] = [{"T": "AAPL", "c": 110.0}]  # a new session closed
    await src._refresh_eod()
    u = cache.get("AAPL")
    assert (u.price, u.reference_price) == (110.0, 100.0)
    await src.stop()


async def test_eod_remove_then_add_does_not_write_untracked():
    fake = FakeRESTClient(
        snapshot_error=FORBIDDEN,
        grouped={
            days_ago(1): [{"T": "AAPL", "c": 1.0}, {"T": "B", "c": 2.0}],
            days_ago(2): [{"T": "AAPL", "c": 0.9}, {"T": "B", "c": 1.9}],
        },
    )
    cache = PriceCache()
    src = MassiveDataSource("k", cache, client=fake)
    await src.start(["AAPL"])
    assert "B" not in cache  # whole-market map, but only tracked tickers are written
    await src.remove_ticker("AAPL")
    await src._refresh_eod()
    assert "AAPL" not in cache
    await src.stop()
