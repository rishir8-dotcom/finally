"""SQLite access layer: lazy schema init, seed data, and small repository helpers.

One shared connection guarded by a lock. Every statement is tiny (single-user app),
so routes call these synchronously; the event loop never blocks for long.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_USER = "default"
DEFAULT_CASH = 10000.0
DEFAULT_WATCHLIST = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
REPO_ROOT = Path(__file__).resolve().parents[3]


def default_db_path() -> Path:
    raw = os.environ.get("DB_PATH", "").strip()
    return Path(raw) if raw else REPO_ROOT / "db" / "finally.db"


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.RLock()

    # -- lifecycle -------------------------------------------------------------------

    def init(self) -> None:
        """Create tables if missing and seed the default user + watchlist if empty."""
        with self._lock:
            self._conn.executescript(SCHEMA_PATH.read_text())
        with self.transaction() as conn:
            if conn.execute("SELECT 1 FROM users_profile WHERE id = ?", (DEFAULT_USER,)).fetchone() is None:
                conn.execute(
                    "INSERT INTO users_profile (id, cash_balance, created_at) VALUES (?, ?, ?)",
                    (DEFAULT_USER, DEFAULT_CASH, now_iso()),
                )
                ts = now_iso()
                conn.executemany(
                    "INSERT OR IGNORE INTO watchlist (id, user_id, ticker, added_at) VALUES (?, ?, ?, ?)",
                    [(new_id(), DEFAULT_USER, t, ts) for t in DEFAULT_WATCHLIST],
                )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialized, atomic unit of work (BEGIN IMMEDIATE ... COMMIT / ROLLBACK)."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
            else:
                if self._conn.in_transaction:
                    self._conn.execute("COMMIT")

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    # -- users_profile ---------------------------------------------------------------

    def get_cash(self, user_id: str = DEFAULT_USER) -> float:
        rows = self._query("SELECT cash_balance FROM users_profile WHERE id = ?", (user_id,))
        return float(rows[0]["cash_balance"]) if rows else 0.0

    # -- watchlist -------------------------------------------------------------------

    def get_watchlist(self, user_id: str = DEFAULT_USER) -> list[dict[str, str]]:
        rows = self._query(
            "SELECT ticker, added_at FROM watchlist WHERE user_id = ? ORDER BY added_at, rowid",
            (user_id,),
        )
        return [{"ticker": r["ticker"], "added_at": r["added_at"]} for r in rows]

    def watchlist_tickers(self, user_id: str = DEFAULT_USER) -> list[str]:
        return [w["ticker"] for w in self.get_watchlist(user_id)]

    def add_watchlist(self, ticker: str, user_id: str = DEFAULT_USER) -> dict[str, str] | None:
        """Insert; returns the row, or None if the ticker is already present."""
        added_at = now_iso()
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO watchlist (id, user_id, ticker, added_at) VALUES (?, ?, ?, ?)",
                (new_id(), user_id, ticker, added_at),
            )
            if cur.rowcount == 0:
                return None
        return {"ticker": ticker, "added_at": added_at}

    def remove_watchlist(self, ticker: str, user_id: str = DEFAULT_USER) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM watchlist WHERE user_id = ? AND ticker = ?", (user_id, ticker)
            )
            return cur.rowcount > 0

    # -- positions / trades ----------------------------------------------------------

    def get_positions(self, user_id: str = DEFAULT_USER) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT ticker, quantity, avg_cost, updated_at FROM positions "
            "WHERE user_id = ? AND quantity > 0 ORDER BY ticker",
            (user_id,),
        )
        return [dict(r) for r in rows]

    def position_tickers(self, user_id: str = DEFAULT_USER) -> list[str]:
        return [p["ticker"] for p in self.get_positions(user_id)]

    def last_trade_prices(self, tickers: list[str], user_id: str = DEFAULT_USER) -> dict[str, float]:
        """Most recent fill price per ticker (restart continuity for the simulator)."""
        out: dict[str, float] = {}
        for t in tickers:
            rows = self._query(
                "SELECT price FROM trades WHERE user_id = ? AND ticker = ? "
                "ORDER BY executed_at DESC, rowid DESC LIMIT 1",
                (user_id, t),
            )
            if rows:
                out[t] = float(rows[0]["price"])
        return out

    # -- snapshots -------------------------------------------------------------------

    def record_snapshot(self, total_value: float, user_id: str = DEFAULT_USER) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO portfolio_snapshots (id, user_id, total_value, recorded_at) "
                "VALUES (?, ?, ?, ?)",
                (new_id(), user_id, round(total_value, 2), now_iso()),
            )

    def get_snapshots(self, user_id: str = DEFAULT_USER) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT total_value, recorded_at FROM portfolio_snapshots WHERE user_id = ? "
            "ORDER BY recorded_at, rowid",
            (user_id,),
        )
        return [{"total_value": float(r["total_value"]), "recorded_at": r["recorded_at"]} for r in rows]

    # -- chat ------------------------------------------------------------------------

    def add_chat_message(
        self,
        role: str,
        content: str,
        actions: list[dict] | None = None,
        user_id: str = DEFAULT_USER,
    ) -> dict[str, Any]:
        msg = {
            "id": new_id(),
            "role": role,
            "content": content,
            "actions": actions,
            "created_at": now_iso(),
        }
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO chat_messages (id, user_id, role, content, actions, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    msg["id"],
                    user_id,
                    role,
                    content,
                    None if actions is None else json.dumps(actions),
                    msg["created_at"],
                ),
            )
        return msg

    def get_chat_messages(self, limit: int = 50, user_id: str = DEFAULT_USER) -> list[dict[str, Any]]:
        """The most recent `limit` messages, oldest first."""
        rows = self._query(
            "SELECT id, role, content, actions, created_at FROM chat_messages WHERE user_id = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (user_id, limit),
        )
        return [
            {
                "id": r["id"],
                "role": r["role"],
                "content": r["content"],
                "actions": None if r["actions"] is None else json.loads(r["actions"]),
                "created_at": r["created_at"],
            }
            for r in reversed(rows)
        ]
