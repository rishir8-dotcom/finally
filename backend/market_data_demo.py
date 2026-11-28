"""FinAlly market data demo: a live terminal dashboard that also checks the pipeline works.

Run from backend/:

    uv run --extra dev market_data_demo.py                 # 30s live dashboard
    uv run --extra dev market_data_demo.py --duration 60
    uv run --extra dev market_data_demo.py --plain         # no full-screen UI (CI, logs)

It uses only the public `app.market` API, the same way the app will:

    create_market_data_source() -> SimulatorDataSource -> PriceCache -> SSE price_events()

The dashboard is drawn from the SSE frames, not from the cache directly, so what you
see is what the browser would receive. Partway through, the demo adds a ticker to the
tracked set (as if the user added it to the watchlist) and later removes it.

When the run ends it prints a session summary and a PASS/FAIL check list. The exit
code is 0 only if every check passed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from collections import deque
from dataclasses import dataclass, field

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from app.market import PriceCache, create_market_data_source
from app.market.seed_prices import SEED_PRICES
from app.market.stream import price_events

DEFAULT_TICKERS = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]
EXTRA_TICKER = "PYPL"  # added at 1/3 of the run, removed at 2/3
SPARK_CHARS = "▁▂▃▄▅▆▇█"
SPARK_LEN = 40
EXPECTED_KEYS = {
    "ticker", "price", "previous_price", "timestamp", "reference_price",
    "change", "change_percent", "direction", "day_change", "day_change_percent",
}  # fmt: skip


# --------------------------------------------------------------------------- SSE client


class FakeRequest:
    """Just enough of a Starlette Request for price_events(): it only asks if we left."""

    def __init__(self) -> None:
        self.disconnected = False

    async def is_disconnected(self) -> bool:
        return self.disconnected


@dataclass
class ClientState:
    """What a browser would hold: the latest SSE snapshot plus local history."""

    snapshot: dict[str, dict] = field(default_factory=dict)
    history: dict[str, deque] = field(default_factory=dict)
    frames: int = 0
    frame_times: list[float] = field(default_factory=list)
    retry_seen: bool = False
    bad_frames: list[str] = field(default_factory=list)
    events: deque = field(default_factory=lambda: deque(maxlen=6))

    def apply(self, frame: str) -> None:
        if frame.startswith("retry:"):
            self.retry_seen = True
            return
        if not frame.startswith("data: "):
            return  # ": ping" heartbeat
        payload = json.loads(frame[len("data: ") :])
        self.frames += 1
        self.frame_times.append(time.monotonic())
        self.snapshot = payload  # clients replace, not merge
        for ticker, u in payload.items():
            if set(u) != EXPECTED_KEYS or not (math.isfinite(u["price"]) and u["price"] > 0):
                self.bad_frames.append(f"{ticker}: {u}")
            hist = self.history.setdefault(ticker, deque(maxlen=SPARK_LEN))
            if not hist or hist[-1] != u["price"]:
                hist.append(u["price"])
            if abs(u["change_percent"]) >= 1.0:  # simulator "event": a sudden 2-5% move
                self.log(
                    f"{'▲' if u['direction'] == 'up' else '▼'} {ticker} "
                    f"{u['change_percent']:+.2f}% → ${u['price']:,.2f}",
                    "green" if u["direction"] == "up" else "red",
                )

    def log(self, message: str, style: str = "bright_white") -> None:
        self.events.appendleft((time.strftime("%H:%M:%S"), message, style))


async def consume_sse(cache: PriceCache, request: FakeRequest, state: ClientState) -> None:
    """Read the real SSE generator the way EventSource would."""
    async for frame in price_events(cache, request, interval=0.5):
        state.apply(frame.rstrip("\n"))


# --------------------------------------------------------------------------- rendering


def sparkline(values) -> str:
    values = list(values)
    if len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    if hi == lo:
        return SPARK_CHARS[3] * len(values)
    n = len(SPARK_CHARS) - 1
    return "".join(SPARK_CHARS[round((v - lo) / (hi - lo) * n)] for v in values)


def signed(value: float | None, fmt: str, suffix: str = "") -> Text:
    if value is None:
        return Text("—", style="bright_black")
    style = "green" if value > 0 else "red" if value < 0 else "bright_black"
    return Text(f"{value:{fmt}}{suffix}", style=style)


def render(state: ClientState, source, elapsed: float, duration: float) -> Group:
    status = source.status()
    badge = Text(
        f" {status.mode.upper()} ",
        style="bold black on green" if status.healthy else "bold white on red",
    )
    header = Text.assemble(
        ("FinAlly ", "bold #ecad0a"),
        ("Market Data Demo  ", "bold bright_white"),
        badge,
        (f"  {elapsed:4.1f}s / {duration:.0f}s", "bright_cyan"),
        (f"  ·  {len(state.snapshot)} tickers  ·  {state.frames} SSE frames", "bright_white"),
        ("  ·  Ctrl+C to stop", "bright_black italic"),
    )

    table = Table(expand=True, border_style="bright_black", header_style="bold bright_white")
    table.add_column("Ticker", style="bold bright_white", width=7)
    table.add_column("Price", justify="right", width=11)
    table.add_column("Tick", justify="right", width=8)
    table.add_column("", width=2)
    table.add_column("Day %", justify="right", width=8)
    table.add_column("Since start of session", no_wrap=True, ratio=1)

    for ticker in sorted(state.snapshot, key=lambda t: (DEFAULT_TICKERS + [t]).index(t)):
        u = state.snapshot[ticker]
        arrow = {"up": ("▲", "green"), "down": ("▼", "red")}.get(
            u["direction"], ("─", "bright_black")
        )
        price_style = {"up": "green", "down": "red"}.get(u["direction"], "bright_white")
        table.add_row(
            ticker,
            Text(f"${u['price']:,.2f}", style=price_style),
            signed(u["change"], "+.2f"),
            Text(*arrow),
            signed(u["day_change_percent"], "+.2f", "%"),
            Text(sparkline(state.history.get(ticker, [])), style="#209dd7"),
        )

    log = Text()
    for stamp, message, style in state.events:
        log.append(f"{stamp}  ", style="bright_black")
        log.append(message + "\n", style=style)
    if not state.events:
        log.append(
            "Watching for big moves (≥1% in one tick) and watchlist changes…", "bright_black italic"
        )

    return Group(
        Panel(header, border_style="#ecad0a"),
        Panel(table, title="Live prices (from the SSE stream)", border_style="bright_black"),
        Panel(log, title="Events", border_style="bright_black", height=8),
    )


# --------------------------------------------------------------------------- checks


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


async def run(duration: float, plain: bool) -> int:
    console = Console()
    checks: list[Check] = []

    cache = PriceCache()
    source = create_market_data_source(cache, env={})  # no MASSIVE_API_KEY → simulator

    checks.append(
        Check(
            "Factory picks the simulator without an API key", source.status().source == "simulator"
        )
    )

    await source.start(DEFAULT_TICKERS)
    priced = [t for t in DEFAULT_TICKERS if cache.get_price(t) is not None]
    checks.append(
        Check(
            "All 10 default tickers priced as soon as start() returns",
            len(priced) == 10,
            f"{len(priced)}/10",
        )
    )
    seed_ok = all(math.isclose(cache.get_price(t), SEED_PRICES[t], rel_tol=0.01) for t in priced)
    checks.append(Check("Opening prices match the seed prices", seed_ok))

    state = ClientState()
    request = FakeRequest()
    sse_task = asyncio.create_task(consume_sse(cache, request, state))

    added_priced = removed_gone = removed_from_sse = None
    removed_at = 0.0
    start = time.monotonic()
    live = (
        None
        if plain
        else Live(
            render(state, source, 0, duration), console=console, screen=True, refresh_per_second=8
        )
    )
    try:
        if live:
            live.start()
        last_plain = 0.0
        while (elapsed := time.monotonic() - start) < duration:
            await asyncio.sleep(0.1)

            if added_priced is None and elapsed >= duration / 3:
                await source.set_tickers([*DEFAULT_TICKERS, EXTRA_TICKER])  # watchlist ∪ positions
                added_priced = cache.get_price(EXTRA_TICKER) is not None
                state.log(f"+ {EXTRA_TICKER} added to the tracked set", "bold #209dd7")
            if removed_gone is None and elapsed >= 2 * duration / 3:
                await source.set_tickers(DEFAULT_TICKERS)
                removed_gone = EXTRA_TICKER not in cache
                state.log(f"− {EXTRA_TICKER} removed from the tracked set", "bold #753991")
                removed_at = time.monotonic()
            if (
                removed_gone is not None
                and removed_from_sse is None
                and time.monotonic() - removed_at > 1.5
            ):
                removed_from_sse = EXTRA_TICKER not in state.snapshot

            if live:
                live.update(render(state, source, elapsed, duration))
            elif elapsed - last_plain >= 5:
                last_plain = elapsed
                aapl = state.snapshot.get("AAPL", {})
                console.print(
                    f"[bright_black]{elapsed:5.1f}s[/]  {state.frames} frames  "
                    f"{len(state.snapshot)} tickers  AAPL ${aapl.get('price', 0):,.2f}"
                )
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass  # Ctrl+C: stop early, still print the summary
    finally:
        if live:
            live.stop()
        request.disconnected = True  # browser tab closed
        await asyncio.wait_for(sse_task, timeout=2)
        status_before_stop = source.status()
        await source.stop()

    elapsed = time.monotonic() - start
    version_after_stop = cache.version
    await asyncio.sleep(1.2)
    checks.append(Check("No cache writes after stop()", cache.version == version_after_stop))

    checks.append(
        Check(
            "Source reports healthy, simulated mode",
            status_before_stop.healthy and status_before_stop.mode == "simulated",
            f"mode={status_before_stop.mode}",
        )
    )
    checks.append(Check("SSE stream opened with a retry: directive", state.retry_seen))

    gaps = [b - a for a, b in zip(state.frame_times, state.frame_times[1:])]
    avg_gap = sum(gaps) / len(gaps) if gaps else math.inf
    checks.append(
        Check(
            "SSE frames arrive about every 500ms",
            0.4 <= avg_gap <= 0.8,
            f"avg {avg_gap * 1000:.0f}ms over {state.frames} frames",
        )
    )
    checks.append(
        Check(
            "Every frame has the full PriceUpdate shape and a valid price",
            not state.bad_frames and state.frames > 0,
            f"{len(state.bad_frames)} bad" if state.bad_frames else "",
        )
    )
    moved = [t for t in DEFAULT_TICKERS if len(set(state.history.get(t, []))) >= 3]
    checks.append(Check("Every ticker's price moved", len(moved) == 10, f"{len(moved)}/10"))
    final = {t: cache.get(t) for t in DEFAULT_TICKERS}
    refs_ok = all(u and u.reference_price == SEED_PRICES[t] for t, u in final.items())
    checks.append(Check("Day change is measured from the session open", refs_ok))

    if added_priced is None:
        checks.append(Check("Adding / removing a ticker (run was too short to test)", False))
    else:
        checks.append(Check(f"Added ticker {EXTRA_TICKER} is priced immediately", added_priced))
        checks.append(Check(f"Removed ticker {EXTRA_TICKER} leaves the cache", bool(removed_gone)))
        checks.append(
            Check(f"Removed ticker {EXTRA_TICKER} leaves the SSE snapshot", bool(removed_from_sse))
        )

    # ---- summary
    console.print()
    console.print(f"[bold #ecad0a]FinAlly[/] [bold]session summary[/] ({elapsed:.1f}s)")
    summary = Table(border_style="bright_black", header_style="bold bright_white")
    summary.add_column("Ticker", style="bold")
    summary.add_column("Open", justify="right")
    summary.add_column("Close", justify="right")
    summary.add_column("Change", justify="right")
    summary.add_column("Range", justify="right")
    for t, u in final.items():
        hist = state.history.get(t) or [u.price]
        summary.add_row(
            t,
            f"${SEED_PRICES[t]:,.2f}",
            f"${u.price:,.2f}",
            signed(u.day_change_percent, "+.2f", "%"),
            f"${min(hist):,.2f} – ${max(hist):,.2f}",
        )
    console.print(summary)

    results = Table(border_style="bright_black", header_style="bold bright_white", title="Checks")
    results.add_column("", width=4)
    results.add_column("Check")
    results.add_column("Detail", style="bright_black")
    for c in checks:
        results.add_row(
            Text("PASS", "bold green") if c.passed else Text("FAIL", "bold red"), c.name, c.detail
        )
    console.print(results)

    failed = [c for c in checks if not c.passed]
    if failed:
        console.print(f"[bold red]{len(failed)} of {len(checks)} checks failed.[/]")
        return 1
    console.print(
        f"[bold green]All {len(checks)} checks passed. The market data pipeline works.[/]"
    )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--duration", type=float, default=30, help="seconds to run (default 30, minimum 6)"
    )
    parser.add_argument(
        "--plain", action="store_true", help="print progress lines instead of the full-screen UI"
    )
    args = parser.parse_args()
    plain = args.plain or not sys.stdout.isatty()
    try:
        sys.exit(asyncio.run(run(max(args.duration, 6), plain)))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
