import { expect, test } from "@playwright/test";
import { getPortfolio, openApp, positionOf, readMoney, trade } from "./helpers";

// Uses MSFT so it doesn't collide with the chat spec (AAPL/NVDA).
const TICKER = "MSFT";

test.describe.serial("Trading", () => {
  test("buy shares: cash decreases, position appears, portfolio updates", async ({ page, request }) => {
    await openApp(page);
    const before = await getPortfolio(request);
    const qtyBefore = positionOf(before, TICKER)?.quantity ?? 0;
    const cashShownBefore = await readMoney(page.getByTestId("cash-balance"));

    await trade(page, "buy", TICKER, 5);

    // Position row appears in the UI.
    await expect(page.getByTestId(`position-row-${TICKER}`)).toBeVisible();
    await expect(page.getByTestId(`position-row-${TICKER}`)).toContainText(TICKER);

    // Backend state.
    await expect.poll(async () => positionOf(await getPortfolio(request), TICKER)?.quantity).toBeCloseTo(qtyBefore + 5, 4);
    const after = await getPortfolio(request);
    expect(after.cash_balance).toBeLessThan(before.cash_balance);
    const pos = positionOf(after, TICKER)!;
    expect(pos.avg_cost).toBeGreaterThan(0);

    // Header cash reflects the purchase.
    await expect.poll(() => readMoney(page.getByTestId("cash-balance"))).toBeLessThan(cashShownBefore);
    // Total value stays ≈ cash + positions (no fees, instant fill).
    expect(after.total_value).toBeCloseTo(after.cash_balance + after.positions_value, 2);
  });

  test("sell some shares: cash increases, position quantity shrinks", async ({ page, request }) => {
    await openApp(page);
    const before = await getPortfolio(request);
    const qtyBefore = positionOf(before, TICKER)!.quantity;
    const cashShownBefore = await readMoney(page.getByTestId("cash-balance"));

    await trade(page, "sell", TICKER, 2);

    await expect.poll(async () => positionOf(await getPortfolio(request), TICKER)?.quantity).toBeCloseTo(qtyBefore - 2, 4);
    const after = await getPortfolio(request);
    expect(after.cash_balance).toBeGreaterThan(before.cash_balance);
    await expect(page.getByTestId(`position-row-${TICKER}`)).toBeVisible();
    await expect.poll(() => readMoney(page.getByTestId("cash-balance"))).toBeGreaterThan(cashShownBefore);
  });

  test("selling more than owned is rejected with an error", async ({ page, request }) => {
    await openApp(page);
    const before = await getPortfolio(request);

    await trade(page, "sell", TICKER, 100000);

    await expect(page.getByTestId("trade-error")).toBeVisible();
    await expect(page.getByTestId("trade-error")).not.toBeEmpty();
    const after = await getPortfolio(request);
    expect(after.cash_balance).toBeCloseTo(before.cash_balance, 4);
    expect(positionOf(after, TICKER)?.quantity).toBeCloseTo(positionOf(before, TICKER)!.quantity, 4);
  });

  test("buying with insufficient cash is rejected with an error", async ({ page, request }) => {
    await openApp(page);
    const before = await getPortfolio(request);

    await trade(page, "buy", TICKER, 1000000);

    await expect(page.getByTestId("trade-error")).toBeVisible();
    const after = await getPortfolio(request);
    expect(after.cash_balance).toBeCloseTo(before.cash_balance, 4);
  });

  test("sell the rest: position disappears", async ({ page, request }) => {
    await openApp(page);
    const qty = positionOf(await getPortfolio(request), TICKER)!.quantity;

    await trade(page, "sell", TICKER, qty);

    await expect(page.getByTestId(`position-row-${TICKER}`)).toHaveCount(0);
    await expect.poll(async () => positionOf(await getPortfolio(request), TICKER)).toBeUndefined();
  });

  test("API contract: trade response shape and validation codes", async ({ request }) => {
    const ok = await request.post("/api/portfolio/trade", { data: { ticker: "aapl", quantity: 1, side: "buy" } });
    expect(ok.status()).toBe(200);
    const body = await ok.json();
    expect(body.trade).toMatchObject({ ticker: "AAPL", side: "buy", quantity: 1 });
    expect(body.trade.price).toBeGreaterThan(0);
    expect(body.portfolio).toHaveProperty("cash_balance");

    const bad = await request.post("/api/portfolio/trade", { data: { ticker: "AAPL", quantity: 0, side: "buy" } });
    expect(bad.status()).toBe(400);
    expect(typeof (await bad.json()).detail).toBe("string");

    const tooMany = await request.post("/api/portfolio/trade", { data: { ticker: "AAPL", quantity: 100000, side: "sell" } });
    expect(tooMany.status()).toBe(400);

    // Clean up so later specs see a predictable AAPL position.
    const undo = await request.post("/api/portfolio/trade", { data: { ticker: "AAPL", quantity: 1, side: "sell" } });
    expect(undo.status()).toBe(200);
  });
});
