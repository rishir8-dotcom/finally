"""REST API routes (planning/API_CONTRACT.md). SSE lives in app.market.stream."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app.llm import handle_chat
from app.services import ServiceError, Services

router = APIRouter(prefix="/api")

CHAT_HISTORY_LIMIT = 50


class TradeRequest(BaseModel):
    ticker: str
    quantity: float
    side: str


class WatchlistAddRequest(BaseModel):
    ticker: str


class ChatRequest(BaseModel):
    message: str


def services(request: Request) -> Services:
    return request.app.state.services


def _http(e: ServiceError) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.detail)


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    # 200 even when market data is unhealthy: the app is up; the header badge shows it.
    return {"status": "ok", "market": asdict(request.app.state.market.status())}


@router.get("/portfolio")
async def get_portfolio(request: Request) -> dict[str, Any]:
    return services(request).portfolio_view()


@router.post("/portfolio/trade")
async def post_trade(body: TradeRequest, request: Request) -> dict[str, Any]:
    svc = services(request)
    try:
        trade = await svc.trade(body.ticker, body.side.strip().lower(), body.quantity)
    except ServiceError as e:
        raise _http(e) from None
    return {"trade": trade, "portfolio": svc.portfolio_view()}


@router.get("/portfolio/history")
async def get_history(request: Request) -> dict[str, Any]:
    svc = services(request)
    return {"snapshots": svc.db.get_snapshots(svc.user_id)}


@router.get("/watchlist")
async def get_watchlist(request: Request) -> dict[str, Any]:
    return {"watchlist": services(request).watchlist_view()}


@router.post("/watchlist", status_code=201)
async def post_watchlist(body: WatchlistAddRequest, request: Request) -> dict[str, str]:
    try:
        return await services(request).add_watchlist(body.ticker)
    except ServiceError as e:
        raise _http(e) from None


@router.delete("/watchlist/{ticker}", status_code=204)
async def delete_watchlist(ticker: str, request: Request) -> Response:
    try:
        await services(request).remove_watchlist(ticker)
    except ServiceError as e:
        raise _http(e) from None
    return Response(status_code=204)


@router.get("/chat")
async def get_chat(request: Request) -> dict[str, Any]:
    svc = services(request)
    return {"messages": svc.db.get_chat_messages(CHAT_HISTORY_LIMIT, svc.user_id)}


@router.post("/chat")
async def post_chat(body: ChatRequest, request: Request) -> dict[str, Any]:
    text = body.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message must not be empty")
    message = await handle_chat(services(request), request.app.state.llm, text)
    return {"message": message}
