"""Structured output schema the LLM must return (PLAN.md §9)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TradeInstruction(BaseModel):
    ticker: str = Field(description="Ticker symbol, e.g. AAPL")
    side: Literal["buy", "sell"]
    quantity: float = Field(description="Number of shares (may be fractional), > 0")


class WatchlistChange(BaseModel):
    ticker: str = Field(description="Ticker symbol, e.g. PYPL")
    action: Literal["add", "remove"]


class ChatResponse(BaseModel):
    message: str = Field(description="Conversational reply shown to the user")
    trades: list[TradeInstruction] = Field(
        default_factory=list,
        description="Trades to execute now, in order. Empty unless the user asked or agreed.",
    )
    watchlist_changes: list[WatchlistChange] = Field(
        default_factory=list, description="Watchlist additions/removals to apply now"
    )
