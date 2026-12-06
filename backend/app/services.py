"""Business logic shared by the REST routes and the LLM chat flow.

Routes and chat call the same functions, so manual and AI trades get identical
validation, tracked-ticker reconciliation, and snapshots.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Literal

from app.db import DEFAULT_USER, Database, new_id, now_iso
from app.market import MarketDataSource, PriceCache, is_well_formed, normalize_ticker

EPSILON = 1e-9
PRICE_WAIT_STEPS = 10  # x 0.2s: give snapshot-mode polling a moment to price a new ticker
PRICE_WAIT_INTERVAL = 0.2


class ServiceError(Exception):
    """A user-facing failure. `status_code` is the HTTP status the route returns."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class Services:
    db: Database
    cache: PriceCache
    source: MarketDataSource
    user_id: str = DEFAULT_USER

    # -- tracked tickers (PLAN.md §6) ------------------------------------------------

    async def sync_tracked_tickers(self) -> None:
        """Tracked = watchlist ∪ open positions. The only place this rule lives."""
        wanted = set(self.db.watchlist_tickers(self.user_id)) | set(
            self.db.position_tickers(self.user_id)
        )
        await self.source.set_tickers(wanted)

    def tracked_tickers(self) -> set[str]:
        return set(self.db.watchlist_tickers(self.user_id)) | set(
            self.db.position_tickers(self.user_id)
        )

    # -- portfolio -------------------------------------------------------------------

    def portfolio_view(self) -> dict[str, Any]:
        cash = self.db.get_cash(self.user_id)
        positions = []
        positions_value = 0.0
        cost_basis = 0.0
        for p in self.db.get_positions(self.user_id):
            qty = float(p["quantity"])
            avg = float(p["avg_cost"])
            price = self.cache.get_price(p["ticker"])
            current = price if price is not None else avg
            market_value = qty * current
            pnl = market_value - qty * avg
            pnl_pct = (current - avg) / avg * 100 if avg > 0 else 0.0
            positions_value += market_value
            cost_basis += qty * avg
            positions.append(
                {
                    "ticker": p["ticker"],
                    "quantity": round(qty, 4),
                    "avg_cost": round(avg, 4),
                    "current_price": current,
                    "market_value": round(market_value, 2),
                    "unrealized_pnl": round(pnl, 2),
                    "unrealized_pnl_percent": round(pnl_pct, 2),
                }
            )
        return {
            "cash_balance": round(cash, 2),
            "positions_value": round(positions_value, 2),
            "total_value": round(cash + positions_value, 2),
            "unrealized_pnl": round(positions_value - cost_basis, 2),
            "positions": positions,
        }

    def record_snapshot(self) -> None:
        self.db.record_snapshot(self.portfolio_view()["total_value"], self.user_id)

    async def trade(self, ticker: str, side: str, quantity: float) -> dict[str, Any]:
        """Validate, price, and fill a market order. Raises ServiceError (400/409)."""
        t = normalize_ticker(ticker or "")
        if side not in ("buy", "sell"):
            raise ServiceError(400, "Side must be 'buy' or 'sell'")
        if not is_well_formed(t):
            raise ServiceError(400, f"Invalid ticker: {ticker!r}")
        try:
            qty = round(float(quantity), 4)
        except (TypeError, ValueError):
            raise ServiceError(400, "Quantity must be a number") from None
        if not qty > 0:
            raise ServiceError(400, "Quantity must be greater than 0")

        try:
            if t not in self.source.get_tickers():
                if side == "sell":
                    # Nothing held in an untracked ticker: fail fast with a clear reason.
                    raise ServiceError(400, f"Insufficient shares: you hold 0 {t}")
                if not await self.source.validate_ticker(t):
                    raise ServiceError(400, f"Unknown ticker: {t}")
                await self.source.add_ticker(t)
                for _ in range(PRICE_WAIT_STEPS):
                    if t in self.cache:
                        break
                    await asyncio.sleep(PRICE_WAIT_INTERVAL)
            price = self.cache.get_price(t)
            if price is None:
                raise ServiceError(409, f"No price available for {t} yet - try again in a moment")
            trade = execute_trade(self.db, t, side, qty, price, self.user_id)  # type: ignore[arg-type]
        finally:
            await self.sync_tracked_tickers()  # drops t again if nothing holds it
        self.record_snapshot()
        return trade

    # -- watchlist -------------------------------------------------------------------

    def watchlist_view(self) -> list[dict[str, Any]]:
        out = []
        for w in self.db.get_watchlist(self.user_id):
            update = self.cache.get(w["ticker"])
            out.append({**w, "price": update.to_dict() if update else None})
        return out

    async def add_watchlist(self, ticker: str) -> dict[str, str]:
        t = normalize_ticker(ticker or "")
        if not is_well_formed(t):
            raise ServiceError(400, f"Invalid ticker: {ticker!r}")
        if t in self.db.watchlist_tickers(self.user_id):
            raise ServiceError(409, f"{t} is already in the watchlist")
        if not await self.source.validate_ticker(t):
            raise ServiceError(400, f"Unknown ticker: {t}")
        row = self.db.add_watchlist(t, self.user_id)
        if row is None:
            raise ServiceError(409, f"{t} is already in the watchlist")
        await self.sync_tracked_tickers()
        return row

    async def remove_watchlist(self, ticker: str) -> None:
        t = normalize_ticker(ticker or "")
        if not self.db.remove_watchlist(t, self.user_id):
            raise ServiceError(404, f"{t} is not in the watchlist")
        await self.sync_tracked_tickers()


def execute_trade(
    db: Database,
    ticker: str,
    side: Literal["buy", "sell"],
    quantity: float,
    price: float,
    user_id: str = DEFAULT_USER,
) -> dict[str, Any]:
    """Atomically apply a fill to cash, positions and the trade log.

    Raises ServiceError(400) for insufficient cash / shares. Selling the entire
    position deletes the row. Buying updates the weighted average cost.
    """
    qty = round(quantity, 4)
    if qty <= 0:
        raise ServiceError(400, "Quantity must be greater than 0")
    if price <= 0:
        raise ServiceError(409, f"No valid price for {ticker}")
    notional = round(qty * price, 2)
    ts = now_iso()

    with db.transaction() as conn:
        cash_row = conn.execute(
            "SELECT cash_balance FROM users_profile WHERE id = ?", (user_id,)
        ).fetchone()
        cash = float(cash_row["cash_balance"]) if cash_row else 0.0
        pos = conn.execute(
            "SELECT quantity, avg_cost FROM positions WHERE user_id = ? AND ticker = ?",
            (user_id, ticker),
        ).fetchone()
        held = float(pos["quantity"]) if pos else 0.0
        avg = float(pos["avg_cost"]) if pos else 0.0

        if side == "buy":
            if notional > cash + EPSILON:
                raise ServiceError(
                    400,
                    f"Insufficient cash: buying {qty:g} {ticker} costs ${notional:,.2f}, "
                    f"you have ${cash:,.2f}",
                )
            new_qty = round(held + qty, 4)
            new_avg = (held * avg + qty * price) / new_qty
            new_cash = round(cash - notional, 2)
            conn.execute(
                "INSERT INTO positions (id, user_id, ticker, quantity, avg_cost, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (user_id, ticker) DO UPDATE SET "
                "quantity = excluded.quantity, avg_cost = excluded.avg_cost, "
                "updated_at = excluded.updated_at",
                (new_id(), user_id, ticker, new_qty, new_avg, ts),
            )
        else:
            if qty > held + EPSILON:
                raise ServiceError(
                    400, f"Insufficient shares: tried to sell {qty:g} {ticker}, you hold {held:g}"
                )
            new_qty = round(held - qty, 4)
            new_cash = round(cash + notional, 2)
            if new_qty <= EPSILON:
                conn.execute(
                    "DELETE FROM positions WHERE user_id = ? AND ticker = ?", (user_id, ticker)
                )
            else:
                conn.execute(
                    "UPDATE positions SET quantity = ?, updated_at = ? "
                    "WHERE user_id = ? AND ticker = ?",
                    (new_qty, ts, user_id, ticker),
                )

        conn.execute(
            "UPDATE users_profile SET cash_balance = ? WHERE id = ?", (new_cash, user_id)
        )
        trade = {
            "id": new_id(),
            "ticker": ticker,
            "side": side,
            "quantity": qty,
            "price": price,
            "executed_at": ts,
        }
        conn.execute(
            "INSERT INTO trades (id, user_id, ticker, side, quantity, price, executed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (trade["id"], user_id, ticker, side, qty, price, ts),
        )
    return trade
