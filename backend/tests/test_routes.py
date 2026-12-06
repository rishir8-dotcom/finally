"""REST routes: status codes and response shapes per planning/API_CONTRACT.md."""

from app.db import DEFAULT_WATCHLIST

POSITION_KEYS = {
    "ticker", "quantity", "avg_cost", "current_price", "market_value",
    "unrealized_pnl", "unrealized_pnl_percent",
}
PORTFOLIO_KEYS = {"cash_balance", "positions_value", "total_value", "unrealized_pnl", "positions"}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["market"]) == {"source", "mode", "healthy", "last_update", "detail"}
    assert body["market"]["source"] == "simulator"


def test_fresh_portfolio(client):
    r = client.get("/api/portfolio")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == PORTFOLIO_KEYS
    assert body["cash_balance"] == 10000.0
    assert body["total_value"] == 10000.0
    assert body["positions"] == []


def test_buy_then_sell(client):
    r = client.post("/api/portfolio/trade", json={"ticker": " aapl ", "quantity": 3, "side": "buy"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body["trade"]) == {"id", "ticker", "side", "quantity", "price", "executed_at"}
    assert body["trade"]["ticker"] == "AAPL"
    assert set(body["portfolio"]) == PORTFOLIO_KEYS
    pos = body["portfolio"]["positions"][0]
    assert set(pos) == POSITION_KEYS and pos["quantity"] == 3
    assert body["portfolio"]["cash_balance"] < 10000

    r = client.post("/api/portfolio/trade", json={"ticker": "AAPL", "quantity": 3, "side": "sell"})
    assert r.status_code == 200
    assert r.json()["portfolio"]["positions"] == []


def test_trade_errors(client):
    cases = [
        ({"ticker": "AAPL", "quantity": 1_000_000, "side": "buy"}, "Insufficient cash"),
        ({"ticker": "AAPL", "quantity": 1, "side": "sell"}, "Insufficient shares"),
        ({"ticker": "AAPL", "quantity": 0, "side": "buy"}, "greater than 0"),
        ({"ticker": "AAPL", "quantity": -2, "side": "buy"}, "greater than 0"),
        ({"ticker": "AAPL", "quantity": 1, "side": "hold"}, "Side"),
        ({"ticker": "$$$", "quantity": 1, "side": "buy"}, "Invalid ticker"),
    ]
    for body, msg in cases:
        r = client.post("/api/portfolio/trade", json=body)
        assert r.status_code == 400, (body, r.text)
        assert msg in r.json()["detail"]


def test_validation_errors_are_400_with_string_detail(client):
    r = client.post("/api/portfolio/trade", json={"ticker": "AAPL"})
    assert r.status_code == 400
    assert isinstance(r.json()["detail"], str)
    r = client.post("/api/portfolio/trade", json={"ticker": "AAPL", "quantity": "x", "side": "buy"})
    assert r.status_code == 400


def test_history(client):
    client.post("/api/portfolio/trade", json={"ticker": "AAPL", "quantity": 1, "side": "buy"})
    r = client.get("/api/portfolio/history")
    assert r.status_code == 200
    snaps = r.json()["snapshots"]
    assert len(snaps) >= 2  # startup snapshot + post-trade snapshot
    assert set(snaps[0]) == {"total_value", "recorded_at"}
    assert snaps == sorted(snaps, key=lambda s: s["recorded_at"])


def test_watchlist_get(client):
    r = client.get("/api/watchlist")
    assert r.status_code == 200
    rows = r.json()["watchlist"]
    assert [w["ticker"] for w in rows] == DEFAULT_WATCHLIST
    first = rows[0]
    assert set(first) == {"ticker", "added_at", "price"}
    assert first["price"]["ticker"] == "AAPL"
    assert {"price", "previous_price", "direction", "day_change_percent"} <= set(first["price"])


def test_watchlist_add_remove(client):
    r = client.post("/api/watchlist", json={"ticker": "pypl"})
    assert r.status_code == 201
    assert r.json()["ticker"] == "PYPL" and "added_at" in r.json()
    assert client.post("/api/watchlist", json={"ticker": "PYPL"}).status_code == 409
    assert client.post("/api/watchlist", json={"ticker": "not valid!"}).status_code == 400

    rows = client.get("/api/watchlist").json()["watchlist"]
    assert rows[-1]["ticker"] == "PYPL" and rows[-1]["price"] is not None

    r = client.delete("/api/watchlist/pypl")
    assert r.status_code == 204 and r.content == b""
    assert client.delete("/api/watchlist/PYPL").status_code == 404


def test_watchlist_remove_not_blocked_by_position(client):
    client.post("/api/portfolio/trade", json={"ticker": "NFLX", "quantity": 1, "side": "buy"})
    assert client.delete("/api/watchlist/NFLX").status_code == 204
    pos = client.get("/api/portfolio").json()["positions"]
    assert pos[0]["ticker"] == "NFLX"
    assert client.app.state.price_cache.get_price("NFLX") is not None  # still tracked


def test_chat_get_empty_then_post(client):
    assert client.get("/api/chat").json() == {"messages": []}
    r = client.post("/api/chat", json={"message": "hi there"})
    assert r.status_code == 200
    msg = r.json()["message"]
    assert set(msg) == {"id", "role", "content", "actions", "created_at"}
    assert msg["role"] == "assistant"
    msgs = client.get("/api/chat").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["actions"] is None


def test_chat_empty_message_400(client):
    assert client.post("/api/chat", json={"message": "   "}).status_code == 400
    assert client.post("/api/chat", json={}).status_code == 400


def test_sse_route_registered(client):
    # Streaming itself is covered by tests/market/test_stream.py; TestClient can't end an
    # infinite stream cleanly, so just check the route exists on the app.
    paths = {getattr(r, "path", None) for r in client.app.routes}
    assert "/api/stream/prices" in paths


def test_static_mount(app_env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app

    static = app_env / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>FinAlly</html>")
    monkeypatch.setenv("STATIC_DIR", str(static))
    with TestClient(create_app()) as c:
        assert "FinAlly" in c.get("/").text
        assert c.get("/api/health").status_code == 200  # API wins over static
