import { expect, test } from "@playwright/test";
import { DEFAULT_TICKERS, getPortfolio, openApp, readMoney } from "./helpers";

// Requires a FRESH database (docker-compose.test.yml provides one). Runs first.
test.describe("Fresh start", () => {
  test("health endpoint reports ok", async ({ request }) => {
    const res = await request.get("/api/health");
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.status).toBe("ok");
    expect(body.market).toHaveProperty("source");
  });

  test("API starts with $10k cash, no positions, default watchlist", async ({ request }) => {
    const p = await getPortfolio(request);
    expect(p.cash_balance).toBeCloseTo(10000, 2);
    expect(p.total_value).toBeCloseTo(10000, 2);
    expect(p.positions).toHaveLength(0);

    const res = await request.get("/api/watchlist");
    const { watchlist } = await res.json();
    expect(watchlist.map((w: { ticker: string }) => w.ticker).sort()).toEqual([...DEFAULT_TICKERS].sort());
  });

  test("UI shows the default watchlist, $10k balance and a connected stream", async ({ page }) => {
    await openApp(page);

    await expect(page.getByTestId("watchlist")).toBeVisible();
    for (const ticker of DEFAULT_TICKERS) {
      await expect(page.getByTestId(`watchlist-row-${ticker}`)).toBeVisible();
      await expect(page.getByTestId(`price-${ticker}`)).toHaveText(/\d/);
    }

    expect(await readMoney(page.getByTestId("cash-balance"))).toBeCloseTo(10000, 0);
    expect(await readMoney(page.getByTestId("total-value"))).toBeCloseTo(10000, 0);
    await expect(page.getByTestId("connection-status")).toHaveAttribute("data-status", "connected");
    await expect(page.getByTestId("market-mode")).toBeVisible();

    for (const id of ["main-chart", "heatmap", "pnl-chart", "positions-table", "chat-panel"]) {
      await expect(page.getByTestId(id)).toBeVisible();
    }
  });

  test("prices are streaming (displayed prices change)", async ({ page }) => {
    await openApp(page);
    // Snapshot every default ticker's price, then wait for at least one to change.
    const read = () =>
      Promise.all(DEFAULT_TICKERS.map((t) => page.getByTestId(`price-${t}`).innerText()));
    const initial = await read();
    await expect
      .poll(async () => (await read()).some((text, i) => text !== initial[i]), { timeout: 15_000 })
      .toBe(true);
  });
});
