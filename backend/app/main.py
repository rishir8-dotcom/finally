"""FinAlly FastAPI app: `uvicorn app.main:app --timeout-graceful-shutdown 3`."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.db import Database, default_db_path
from app.llm import create_llm_client
from app.market import PriceCache, create_market_data_source, create_stream_router
from app.routes import router as api_router
from app.services import Services

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SNAPSHOT_INTERVAL = float(os.environ.get("SNAPSHOT_INTERVAL", "30"))

load_dotenv(REPO_ROOT / ".env", override=False)  # real env always wins

logger = logging.getLogger(__name__)


async def _snapshot_loop(svc: Services, interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            svc.record_snapshot()
        except Exception:  # keep recording even if one write fails
            logger.exception("portfolio snapshot failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database(default_db_path())
    db.init()
    cache = PriceCache()
    held = db.position_tickers()
    # Restart continuity: start held tickers at their last fill (fallback: avg cost).
    initial = {p["ticker"]: float(p["avg_cost"]) for p in db.get_positions()}
    initial.update(db.last_trade_prices(held))
    source = create_market_data_source(cache, initial_prices=initial)
    svc = Services(db=db, cache=cache, source=source)
    await source.start(svc.tracked_tickers())

    app.state.db = db
    app.state.price_cache = cache
    app.state.market = source
    app.state.services = svc
    if not hasattr(app.state, "llm"):  # tests may inject a fake client
        app.state.llm = create_llm_client()

    svc.record_snapshot()  # the P&L chart has a point immediately
    task = asyncio.create_task(_snapshot_loop(svc, SNAPSHOT_INTERVAL))
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await source.stop()
        db.close()


def create_app() -> FastAPI:
    app = FastAPI(title="FinAlly", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Contract: invalid input is a 400 with a human-readable `detail` string.
        parts = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", ()) if x != "body")
            parts.append(f"{loc}: {err.get('msg')}" if loc else str(err.get("msg")))
        return JSONResponse(status_code=400, content={"detail": "; ".join(parts) or "Invalid request"})

    app.include_router(create_stream_router(lambda: app.state.price_cache))
    app.include_router(api_router)

    static_dir = Path(os.environ.get("STATIC_DIR", "").strip() or BACKEND_DIR / "static")
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app


app = create_app()
