"""Deterministic stand-ins for the massive REST client, built from REAL massive models.

Never MagicMock a massive model: that is how a wrong attribute name
(`last_trade.timestamp` instead of `.sip_timestamp`) slipped past 73 tests.
"""

from massive.exceptions import BadResponse
from massive.rest.models import GroupedDailyAgg, TickerSnapshot

FORBIDDEN = BadResponse(
    '{"status":"NOT_AUTHORIZED","request_id":"x","message":"You are not entitled to this data."}'
)
UNAUTHORIZED = BadResponse('{"status":"ERROR","request_id":"x","error":"Unknown API Key"}')


class FakeRESTClient:
    """Deterministic stand-in for massive.RESTClient. Records every call."""

    def __init__(self, snapshots=None, grouped=None, snapshot_error=None):
        self.snapshots: dict[str, dict] = snapshots or {}  # ticker -> raw JSON
        self.grouped: dict[str, list[dict]] = grouped or {}  # "YYYY-MM-DD" -> raw rows
        self.snapshot_error = snapshot_error
        self.calls: list[tuple] = []

    def get_snapshot_all(self, market_type, tickers=None, **_):
        self.calls.append(("snapshot_all", tuple(tickers or ())))
        if self.snapshot_error:
            raise self.snapshot_error
        return [TickerSnapshot.from_dict(self.snapshots[t]) for t in tickers if t in self.snapshots]

    def get_snapshot_ticker(self, market_type, ticker, **_):
        self.calls.append(("snapshot_ticker", ticker))
        if self.snapshot_error:
            raise self.snapshot_error
        if ticker not in self.snapshots:
            raise BadResponse('{"status":"NOT_FOUND","message":"Ticker not found."}')
        return TickerSnapshot.from_dict(self.snapshots[ticker])

    def get_grouped_daily_aggs(self, date, adjusted=None, **_):
        self.calls.append(("grouped", str(date)))
        return [GroupedDailyAgg.from_dict(r) for r in self.grouped.get(str(date), [])]


def snap(ticker, price=None, prev=None, ns=1764331200123456789):
    """Raw snapshot JSON as the API sends it (lastTrade.t is SIP time in ns)."""
    d = {"ticker": ticker}
    if price is not None:
        d["lastTrade"] = {"p": price, "t": ns}
    if prev is not None:
        d["prevDay"] = {"c": prev, "t": 1764277200000}
    return d
