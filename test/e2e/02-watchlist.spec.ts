import { expect, test } from "@playwright/test";
import { getWatchlistTickers, openApp } from "./helpers";

test.describe("Watchlist", () => {
  test("add a ticker, see it stream, then remove it", async ({ page, request }) => {
    const ticker = "PYPL";
    await openApp(page);
    expect(await getWatchlistTickers(request)).not.toContain(ticker);

    // Add (lower-case input exercises server-side normalization).
    await page.getByTestId("watchlist-add-input").fill(ticker.toLowerCase());
    await page.getByTestId("watchlist-add-button").click();

    const row = page.getByTestId(`watchlist-row-${ticker}`);
    await expect(row).toBeVisible();
    await expect(page.getByTestId(`price-${ticker}`)).toHaveText(/\d/);
    await expect.poll(() => getWatchlistTickers(request)).toContain(ticker);

    // Survives a reload (persisted server-side).
    await page.reload();
    await expect(row).toBeVisible();

    // Remove.
    await page.getByTestId(`watchlist-remove-${ticker}`).click();
    await expect(row).toHaveCount(0);
    await expect.poll(() => getWatchlistTickers(request)).not.toContain(ticker);
  });

  test("API rejects duplicates and unknown removals", async ({ request }) => {
    const dup = await request.post("/api/watchlist", { data: { ticker: "AAPL" } });
    expect(dup.status()).toBe(409);

    const missing = await request.delete("/api/watchlist/ZZZZ");
    expect(missing.status()).toBe(404);
  });
});
