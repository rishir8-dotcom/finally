import { expect, test } from "@playwright/test";
import { getPortfolio, getWatchlistTickers, openApp, positionOf, sendChat } from "./helpers";

// Requires LLM_MOCK=true. Mock grammar (team contract):
//   buy <qty> <T> | sell <qty> <T> | add <T> | watch <T> | remove <T> | unwatch <T>
//   reply "Mock: executing your request." if any command matched, else the greeting.
const EXEC = "Mock: executing your request.";
const GREETING = "Mock: hello! I am FinAlly, your AI trading assistant.";

test.describe.serial("AI chat (mock LLM)", () => {
  test("plain message gets the mock greeting with no actions", async ({ page }) => {
    await openApp(page);
    await expect(page.getByTestId("chat-panel")).toBeVisible();

    const reply = await sendChat(page, "Hi there, how is my portfolio?");
    await expect(reply).toContainText(GREETING);
    await expect(reply.getByTestId("chat-action")).toHaveCount(0);

    // The user message is shown too.
    await expect(page.locator('[data-testid="chat-message"][data-role="user"]').last()).toContainText(
      "how is my portfolio",
    );
  });

  test("buy via chat executes and shows a success result inline", async ({ page, request }) => {
    await openApp(page);
    const before = await getPortfolio(request);
    const qtyBefore = positionOf(before, "AAPL")?.quantity ?? 0;

    const reply = await sendChat(page, "buy 2 AAPL");
    await expect(reply).toContainText(EXEC);
    const action = reply.getByTestId("chat-action");
    await expect(action).toHaveCount(1);
    await expect(action).toHaveAttribute("data-status", "success");
    await expect(action).toContainText("AAPL");

    const after = await getPortfolio(request);
    expect(positionOf(after, "AAPL")?.quantity).toBeCloseTo(qtyBefore + 2, 4);
    expect(after.cash_balance).toBeLessThan(before.cash_balance);
    await expect(page.getByTestId("position-row-AAPL")).toBeVisible();
  });

  test("watchlist changes via chat", async ({ page, request }) => {
    await openApp(page);
    const reply = await sendChat(page, "add SHOP");
    await expect(reply).toContainText(EXEC);
    await expect(reply.getByTestId("chat-action")).toHaveAttribute("data-status", "success");
    await expect(page.getByTestId("watchlist-row-SHOP")).toBeVisible();
    expect(await getWatchlistTickers(request)).toContain("SHOP");

    const reply2 = await sendChat(page, "remove SHOP");
    await expect(reply2.getByTestId("chat-action")).toHaveAttribute("data-status", "success");
    await expect(page.getByTestId("watchlist-row-SHOP")).toHaveCount(0);
  });

  test("failed trade stops the batch: failed, then not attempted", async ({ page, request }) => {
    await openApp(page);
    const before = await getPortfolio(request);

    const reply = await sendChat(page, "sell 100000 AAPL and then buy 1 AAPL");
    await expect(reply).toContainText(EXEC);
    const actions = reply.getByTestId("chat-action");
    await expect(actions).toHaveCount(2);
    await expect(actions.nth(0)).toHaveAttribute("data-status", "failed");
    await expect(actions.nth(1)).toHaveAttribute("data-status", "not_attempted");

    const after = await getPortfolio(request);
    expect(after.cash_balance).toBeCloseTo(before.cash_balance, 4);
    expect(positionOf(after, "AAPL")?.quantity).toBeCloseTo(positionOf(before, "AAPL")?.quantity ?? 0, 4);
  });

  test("conversation and action results survive a page reload", async ({ page, request }) => {
    await openApp(page);
    const res = await request.get("/api/chat");
    expect(res.status()).toBe(200);
    const { messages } = await res.json();
    expect(messages.length).toBeGreaterThanOrEqual(8); // 4 turns above, user + assistant each
    const roles = new Set(messages.map((m: { role: string }) => m.role));
    expect(roles).toEqual(new Set(["user", "assistant"]));

    // History is repopulated from GET /api/chat (a UI-only welcome bubble is tolerated).
    await expect
      .poll(() => page.locator('[data-testid="chat-message"]').count())
      .toBeGreaterThanOrEqual(messages.length);
    await expect(page.locator('[data-testid="chat-message"][data-role="assistant"]').last()).toContainText(EXEC);
    await expect(page.locator('[data-testid="chat-action"][data-status="failed"]').first()).toBeVisible();
    await expect(page.locator('[data-testid="chat-action"][data-status="success"]').first()).toBeVisible();
  });
});
