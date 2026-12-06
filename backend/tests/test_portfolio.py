"""Trade execution and P&L math."""

import pytest

from app.db import Database
from app.market import PriceCache, create_market_data_source
from app.services import ServiceError, Services, execute_trade
from tests.app_fakes import StaticSource


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "f.db")
    d.init()
    return d


def position(db, ticker):
    return next((p for p in db.get_positions() if p["ticker"] == ticker), None)


def test_buy_updates_cash_position_and_log(db):
    trade = execute_trade(db, "AAPL", "buy", 10, 100.0)
    assert trade["quantity"] == 10 and trade["price"] == 100.0
    assert db.get_cash() == 9000.0
    assert position(db, "AAPL")["quantity"] == 10
    assert position(db, "AAPL")["avg_cost"] == 100.0


def test_buy_twice_weights_average_cost(db):
    execute_trade(db, "AAPL", "buy", 10, 100.0)
    execute_trade(db, "AAPL", "buy", 30, 200.0)
    p = position(db, "AAPL")
    assert p["quantity"] == 40
    assert p["avg_cost"] == pytest.approx(175.0)
    assert db.get_cash() == pytest.approx(10000 - 1000 - 6000)


def test_buy_insufficient_cash_rejected_and_nothing_changes(db):
    with pytest.raises(ServiceError) as e:
        execute_trade(db, "AAPL", "buy", 101, 100.0)
    assert e.value.status_code == 400 and "Insufficient cash" in e.value.detail
    assert db.get_cash() == 10000.0
    assert db.get_positions() == []


def test_buy_exactly_all_cash_allowed(db):
    execute_trade(db, "AAPL", "buy", 100, 100.0)
    assert db.get_cash() == 0.0


def test_sell_more_than_owned_rejected(db):
    execute_trade(db, "AAPL", "buy", 5, 100.0)
    with pytest.raises(ServiceError) as e:
        execute_trade(db, "AAPL", "sell", 6, 100.0)
    assert e.value.status_code == 400 and "Insufficient shares" in e.value.detail
    assert position(db, "AAPL")["quantity"] == 5


def test_sell_without_position_rejected(db):
    with pytest.raises(ServiceError):
        execute_trade(db, "AAPL", "sell", 1, 100.0)


def test_partial_sell_keeps_avg_cost(db):
    execute_trade(db, "AAPL", "buy", 10, 100.0)
    execute_trade(db, "AAPL", "sell", 4, 150.0)
    p = position(db, "AAPL")
    assert p["quantity"] == 6 and p["avg_cost"] == 100.0
    assert db.get_cash() == pytest.approx(10000 - 1000 + 600)


def test_sell_at_loss_and_full_sell_deletes_row(db):
    execute_trade(db, "AAPL", "buy", 10, 100.0)
    execute_trade(db, "AAPL", "sell", 10, 80.0)
    assert position(db, "AAPL") is None
    assert db.get_cash() == pytest.approx(9800.0)


def test_fractional_quantities_rounded_to_4dp(db):
    trade = execute_trade(db, "AAPL", "buy", 2.123456789, 100.0)
    assert trade["quantity"] == 2.1235
    execute_trade(db, "AAPL", "sell", 2.1235, 100.0)
    assert position(db, "AAPL") is None


def test_zero_or_negative_quantity_rejected(db):
    for q in (0, -1, 0.00001):
        with pytest.raises(ServiceError):
            execute_trade(db, "AAPL", "buy", q, 100.0)


@pytest.fixture
async def svc(db, monkeypatch):
    monkeypatch.setattr("app.services.PRICE_WAIT_INTERVAL", 0.0)
    cache = PriceCache()
    source = StaticSource(cache, unpriceable={"NOPX"})
    s = Services(db=db, cache=cache, source=source)
    await source.start(s.tracked_tickers())
    yield s
    await source.stop()


async def test_real_simulator_integration(db):
    cache = PriceCache()
    source = create_market_data_source(cache, env={})
    s = Services(db=db, cache=cache, source=source)
    await source.start(s.tracked_tickers())
    try:
        trade = await s.trade("PYPL", "buy", 2)
        assert trade["price"] > 0
        assert "PYPL" in source.get_tickers()
    finally:
        await source.stop()


async def test_unpriced_ticker_is_409(svc):
    with pytest.raises(ServiceError) as e:
        await svc.trade("NOPX", "buy", 1)
    assert e.value.status_code == 409
    assert "NOPX" not in svc.source.get_tickers()


async def test_unknown_ticker_is_400(svc):
    with pytest.raises(ServiceError) as e:
        await svc.trade("FAKE", "buy", 1)
    assert e.value.status_code == 400 and "Unknown" in e.value.detail


async def test_portfolio_view_pnl(svc):
    svc.cache.update("AAPL", 100.0)
    await svc.trade("AAPL", "buy", 10)
    svc.cache.update("AAPL", 110.0)
    view = svc.portfolio_view()
    p = view["positions"][0]
    assert p["current_price"] == 110.0
    assert p["market_value"] == 1100.0
    assert p["unrealized_pnl"] == 100.0
    assert p["unrealized_pnl_percent"] == 10.0
    assert view["cash_balance"] == 9000.0
    assert view["positions_value"] == 1100.0
    assert view["total_value"] == 10100.0
    assert view["unrealized_pnl"] == 100.0


async def test_unpriced_position_falls_back_to_avg_cost(svc):
    svc.cache.update("AAPL", 100.0)
    await svc.trade("AAPL", "buy", 1)
    svc.cache.remove("AAPL")
    p = svc.portfolio_view()["positions"][0]
    assert p["current_price"] == 100.0 and p["unrealized_pnl"] == 0.0


async def test_trade_untracked_ticker_tracks_it_until_sold(svc):
    assert "PYPL" not in svc.source.get_tickers()
    await svc.trade("pypl", "buy", 1)
    assert "PYPL" in svc.source.get_tickers()
    await svc.trade("PYPL", "sell", 1)
    assert "PYPL" not in svc.source.get_tickers()


async def test_failed_buy_of_untracked_ticker_untracks_it(svc):
    with pytest.raises(ServiceError):
        await svc.trade("PYPL", "buy", 1_000_000)
    assert "PYPL" not in svc.source.get_tickers()


async def test_removed_watchlist_ticker_stays_tracked_while_held(svc):
    await svc.trade("AAPL", "buy", 1)
    await svc.remove_watchlist("AAPL")
    assert "AAPL" in svc.source.get_tickers()
    assert svc.portfolio_view()["positions"][0]["ticker"] == "AAPL"
    await svc.trade("AAPL", "sell", 1)
    assert "AAPL" not in svc.source.get_tickers()


async def test_trade_records_snapshot(svc):
    before = len(svc.db.get_snapshots())
    await svc.trade("AAPL", "buy", 1)
    assert len(svc.db.get_snapshots()) == before + 1


async def test_invalid_inputs(svc):
    with pytest.raises(ServiceError) as e:
        await svc.trade("not a ticker!", "buy", 1)
    assert e.value.status_code == 400
    with pytest.raises(ServiceError):
        await svc.trade("AAPL", "hold", 1)
    with pytest.raises(ServiceError):
        await svc.trade("AAPL", "buy", "abc")
