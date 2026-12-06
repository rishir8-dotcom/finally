from app.db import DEFAULT_WATCHLIST, Database


def test_init_creates_schema_and_seeds(tmp_path):
    db = Database(tmp_path / "sub" / "finally.db")  # parent dir is created
    db.init()
    assert db.get_cash() == 10000.0
    assert db.watchlist_tickers() == DEFAULT_WATCHLIST
    assert db.get_positions() == []
    assert db.get_chat_messages() == []


def test_init_is_idempotent_and_does_not_reseed(tmp_path):
    path = tmp_path / "finally.db"
    db = Database(path)
    db.init()
    db.remove_watchlist("AAPL")
    db.close()

    db2 = Database(path)
    db2.init()
    assert "AAPL" not in db2.watchlist_tickers()
    assert len(db2.watchlist_tickers()) == 9


def test_watchlist_add_duplicate_returns_none(tmp_path):
    db = Database(tmp_path / "f.db")
    db.init()
    assert db.add_watchlist("PYPL")["ticker"] == "PYPL"
    assert db.add_watchlist("PYPL") is None
    assert db.remove_watchlist("PYPL") is True
    assert db.remove_watchlist("PYPL") is False


def test_chat_messages_roundtrip_and_limit(tmp_path):
    db = Database(tmp_path / "f.db")
    db.init()
    for i in range(5):
        db.add_chat_message("user", f"m{i}")
    db.add_chat_message("assistant", "reply", [{"type": "trade", "status": "success"}])
    msgs = db.get_chat_messages(limit=3)
    assert [m["content"] for m in msgs] == ["m3", "m4", "reply"]  # last 3, oldest first
    assert msgs[-1]["actions"] == [{"type": "trade", "status": "success"}]
    assert msgs[0]["actions"] is None


def test_snapshots_oldest_first(tmp_path):
    db = Database(tmp_path / "f.db")
    db.init()
    db.record_snapshot(10000.0)
    db.record_snapshot(10050.123)
    snaps = db.get_snapshots()
    assert [s["total_value"] for s in snaps] == [10000.0, 10050.12]
