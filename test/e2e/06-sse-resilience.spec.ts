import { expect, test } from "@playwright/test";
import { openApp } from "./helpers";

const STREAM = "**/api/stream/prices";

test.describe("SSE resilience", () => {
  test("indicator leaves 'connected' on disconnect and recovers on reconnect", async ({ page, context }) => {
    await openApp(page);
    const status = page.getByTestId("connection-status");
    await expect(status).toHaveAttribute("data-status", "connected");

    // Cut the network: going offline drops the live EventSource connection, and the
    // route makes every reconnect attempt fail until we lift it.
    await page.route(STREAM, (route) => route.abort("internetdisconnected"));
    await context.setOffline(true);
    await expect(status).toHaveAttribute("data-status", /^(reconnecting|disconnected)$/);

    // Restore: EventSource (or the app's own retry) must reconnect by itself.
    await page.unroute(STREAM);
    await context.setOffline(false);
    await expect(status).toHaveAttribute("data-status", "connected", { timeout: 30_000 });

    // Prices flow again after the reconnect.
    const tickers = ["AAPL", "GOOGL", "MSFT", "TSLA", "NVDA"];
    const initial = await Promise.all(tickers.map((t) => page.getByTestId(`price-${t}`).innerText()));
    await expect
      .poll(async () => {
        const now = await Promise.all(tickers.map((t) => page.getByTestId(`price-${t}`).innerText()));
        return now.some((text, i) => text !== initial[i]);
      }, { timeout: 15_000 })
      .toBe(true);
  });
});
