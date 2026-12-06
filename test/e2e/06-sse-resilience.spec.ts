import { expect, test, type Page } from "@playwright/test";
import { openApp } from "./helpers";

const STREAM = "**/api/stream/prices";

/**
 * Chromium's offline emulation (context.setOffline) does not sever an EventSource that is
 * already open, and the test can't restart the server. So we record every EventSource the
 * page creates and simulate a dropped connection: close the live source and fire its
 * `error` event (readyState CLOSED), which is exactly what the app sees when the browser
 * gives up on a stream. Network-level failure of the reconnect attempts is real: the
 * stream route is aborted until we lift it.
 */
async function trackEventSources(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const Native = window.EventSource;
    const sources: EventSource[] = [];
    (window as unknown as { __sources: EventSource[] }).__sources = sources;
    class Tracked extends Native {
      constructor(url: string | URL, init?: EventSourceInit) {
        super(url, init);
        sources.push(this);
      }
    }
    window.EventSource = Tracked as typeof EventSource;
  });
}

const sourceCount = (page: Page) =>
  page.evaluate(() => (window as unknown as { __sources: EventSource[] }).__sources.length);

async function dropLiveStreams(page: Page): Promise<void> {
  await page.evaluate(() => {
    for (const es of (window as unknown as { __sources: EventSource[] }).__sources) {
      if (es.readyState !== EventSource.CLOSED) {
        es.close();
        es.dispatchEvent(new Event("error"));
      }
    }
  });
}

test.describe("SSE resilience", () => {
  test("indicator leaves 'connected' on disconnect and recovers on reconnect", async ({ page }) => {
    await trackEventSources(page);
    await openApp(page);
    const status = page.getByTestId("connection-status");
    await expect(status).toHaveAttribute("data-status", "connected");
    const created = await sourceCount(page);

    // Outage: every reconnect attempt fails at the network level until unrouted.
    await page.route(STREAM, (route) => route.abort("internetdisconnected"));
    await dropLiveStreams(page);
    await expect(status).toHaveAttribute("data-status", /^(reconnecting|disconnected)$/);

    // The app retries on its own while the server is unreachable...
    await expect.poll(() => sourceCount(page), { timeout: 15_000 }).toBeGreaterThan(created);
    await expect(status).not.toHaveAttribute("data-status", "connected");

    // ...and recovers once the network is back, with no page reload.
    await page.unroute(STREAM);
    await expect(status).toHaveAttribute("data-status", "connected", { timeout: 30_000 });

    const tickers = ["AAPL", "GOOGL", "MSFT", "TSLA", "NVDA"];
    const read = () => Promise.all(tickers.map((t) => page.getByTestId(`price-${t}`).innerText()));
    const initial = await read();
    await expect
      .poll(async () => (await read()).some((text, i) => text !== initial[i]), { timeout: 15_000 })
      .toBe(true);
  });
});
