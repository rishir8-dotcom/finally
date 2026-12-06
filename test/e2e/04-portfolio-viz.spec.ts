import { expect, test } from "@playwright/test";
import { getPortfolio, openApp, positionOf, trade } from "./helpers";

const TICKER = "NVDA";

test.describe("Portfolio visualization", () => {
  test("heatmap shows the held position, coloured by P&L sign", async ({ page, request }) => {
    await openApp(page);
    await trade(page, "buy", TICKER, 1);
    await expect(page.getByTestId(`position-row-${TICKER}`)).toBeVisible();

    const heatmap = page.getByTestId("heatmap");
    await expect(heatmap).toBeVisible();
    const box = await heatmap.boundingBox();
    expect(box!.width).toBeGreaterThan(50);
    expect(box!.height).toBeGreaterThan(50);

    // Contract hook: heatmap-cell-{TICKER} with data-pnl = up | down | flat (sign of unrealized P&L).
    const cell = page.getByTestId(`heatmap-cell-${TICKER}`);
    await expect(cell).toBeVisible();
    await expect(cell).toHaveAttribute("data-pnl", /^(up|down|flat)$/);
    await expect
      .poll(async () => {
        const pnl = positionOf(await getPortfolio(request), TICKER)!.unrealized_pnl;
        const expected = pnl > 0 ? "up" : pnl < 0 ? "down" : "flat";
        const actual = await cell.getAttribute("data-pnl");
        // Prices tick every 500ms; tolerate the UI being a tick behind when P&L is near zero.
        return actual === expected || Math.abs(pnl) < 0.05;
      })
      .toBe(true);
  });

  test("P&L chart has data points from portfolio snapshots", async ({ page, request }) => {
    // Every trade records a snapshot, and earlier specs traded; a 30s background task adds more.
    const res = await request.get("/api/portfolio/history");
    expect(res.status()).toBe(200);
    const { snapshots } = await res.json();
    expect(snapshots.length).toBeGreaterThanOrEqual(2);
    for (const s of snapshots) {
      expect(typeof s.total_value).toBe("number");
      expect(Date.parse(s.recorded_at)).not.toBeNaN();
    }
    // Oldest first.
    const times = snapshots.map((s: { recorded_at: string }) => Date.parse(s.recorded_at));
    expect([...times].sort((a, b) => a - b)).toEqual(times);

    await openApp(page);
    const chart = page.getByTestId("pnl-chart");
    await expect(chart).toBeVisible();
    // Rendered by a chart library: expect an actual drawing surface inside.
    await expect(chart.locator("canvas, svg").first()).toBeVisible();
  });

  test("positions table lists every API position", async ({ page, request }) => {
    await openApp(page);
    const p = await getPortfolio(request);
    await expect(page.getByTestId("positions-table")).toBeVisible();
    for (const pos of p.positions) {
      await expect(page.getByTestId(`position-row-${pos.ticker}`)).toBeVisible();
    }
    // Clean up the NVDA position bought above.
    const nvda = positionOf(p, TICKER);
    if (nvda) {
      const res = await request.post("/api/portfolio/trade", { data: { ticker: TICKER, quantity: nvda.quantity, side: "sell" } });
      expect(res.status()).toBe(200);
    }
  });
});
