"""Chat flow (PLAN.md §9): context -> LLM -> auto-execute -> persist -> respond."""

from __future__ import annotations

import json
import logging
from typing import Any

from app.services import ServiceError, Services

from .client import LLMClient, LLMError, LLMNotConfiguredError
from .schemas import ChatResponse

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 20

SYSTEM_PROMPT = """You are FinAlly, an AI trading assistant inside a simulated trading workstation.
The user trades a virtual portfolio with fake money; market orders fill instantly at the
current price, with no fees. Fractional shares are allowed.

Your job:
- Analyze portfolio composition, risk concentration, and P&L using the context below.
- Suggest trades with brief reasoning.
- Execute trades when the user asks or agrees, by listing them in `trades`. Only include
  trades the user asked for or agreed to. For a dollar amount ("buy $500 of AAPL"), compute
  quantity = dollars / current price from the context.
- Manage the watchlist proactively via `watchlist_changes` when the user asks or it clearly helps.
- Be concise and data-driven. Use plain text, no markdown tables.

Trades and watchlist changes run automatically AFTER you reply, in order; trades stop at
the first failure (e.g. insufficient cash or shares). So never claim an action has already
succeeded - say what you are doing ("Buying 10 AAPL now"). Previous assistant turns include
an [Execution results] note telling you what actually happened; use it to follow up.

Always respond with JSON matching the required schema: `message` (your reply),
`trades` (possibly empty), `watchlist_changes` (possibly empty)."""

FAILURE_MESSAGE = (
    "Sorry - I couldn't process that request right now ({reason}). "
    "No trades or watchlist changes were made. Please try again in a moment."
)


def build_context(services: Services) -> dict[str, Any]:
    portfolio = services.portfolio_view()
    watchlist = []
    for w in services.watchlist_view():
        p = w["price"]
        watchlist.append(
            {
                "ticker": w["ticker"],
                "price": p["price"] if p else None,
                "day_change_percent": p["day_change_percent"] if p else None,
            }
        )
    return {"portfolio": portfolio, "watchlist": watchlist}


def build_system_prompt(services: Services) -> str:
    context = json.dumps(build_context(services), indent=1)
    return f"{SYSTEM_PROMPT}\n\nCurrent portfolio and market context (live):\n{context}"


def history_to_messages(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stored messages -> Anthropic messages, with execution results folded into assistant turns."""
    out: list[dict[str, Any]] = []
    for m in history:
        content = m["content"]
        if m["role"] == "assistant" and m.get("actions"):
            content += "\n\n[Execution results] " + json.dumps(m["actions"])
        out.append({"role": m["role"], "content": content})
    while out and out[0]["role"] != "user":  # the conversation must open with a user turn
        out.pop(0)
    return out


async def execute_actions(services: Services, response: ChatResponse) -> list[dict[str, Any]]:
    """Trades in order, stopping at the first failure; then watchlist changes (independent)."""
    actions: list[dict[str, Any]] = []
    failed = False
    for t in response.trades:
        action: dict[str, Any] = {
            "type": "trade",
            "ticker": t.ticker.strip().upper(),
            "side": t.side,
            "quantity": round(t.quantity, 4),
            "status": "not_attempted",
            "detail": None,
            "price": None,
        }
        if failed:
            action["detail"] = "Skipped because an earlier trade failed"
        else:
            try:
                trade = await services.trade(t.ticker, t.side, t.quantity)
                action.update(status="success", price=trade["price"], quantity=trade["quantity"])
            except ServiceError as e:
                action.update(status="failed", detail=e.detail)
                failed = True
        actions.append(action)

    for c in response.watchlist_changes:
        action = {
            "type": "watchlist",
            "ticker": c.ticker.strip().upper(),
            "action": c.action,
            "status": "success",
            "detail": None,
        }
        try:
            if c.action == "add":
                await services.add_watchlist(c.ticker)
            else:
                await services.remove_watchlist(c.ticker)
        except ServiceError as e:
            action.update(status="failed", detail=e.detail)
        actions.append(action)
    return actions


async def handle_chat(services: Services, llm: LLMClient, user_text: str) -> dict[str, Any]:
    """Returns the stored assistant ChatMessage. Never raises for LLM failures."""
    history = services.db.get_chat_messages(HISTORY_LIMIT, services.user_id)
    messages = history_to_messages(history) + [{"role": "user", "content": user_text}]
    system = build_system_prompt(services)

    services.db.add_chat_message("user", user_text, None, services.user_id)
    try:
        response = await llm.respond(system, messages)
    except LLMError as e:
        logger.warning("LLM call failed: %s", e)
        text = str(e) if isinstance(e, LLMNotConfiguredError) else FAILURE_MESSAGE.format(reason=e)
        return services.db.add_chat_message("assistant", text, [], services.user_id)

    actions = await execute_actions(services, response)
    return services.db.add_chat_message("assistant", response.message, actions, services.user_id)
