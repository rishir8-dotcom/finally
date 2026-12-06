import { expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";

/** Shapes from the team API contract (only the fields the tests use). */
export interface Position {
  ticker: string;
  quantity: number;
  avg_cost: number;
  current_price: number;
  market_value: number;
  unrealized_pnl: number;
  unrealized_pnl_percent: number;
}
export interface PortfolioView {
  cash_balance: number;
  positions_value: number;
  total_value: number;
  unrealized_pnl: number;
  positions: Position[];
}

export const DEFAULT_TICKERS = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"];

/** Parse a displayed money/number string like "$10,000.00", "-$12.34", "(1,234.5)". */
export function parseMoney(text: string | null): number {
  if (!text) return NaN;
  const negative = /-|\(/.test(text);
  const digits = text.replace(/[^0-9.]/g, "");
  const value = parseFloat(digits);
  return negative ? -value : value;
}

export async function readMoney(locator: Locator): Promise<number> {
  return parseMoney(await locator.innerText());
}

export async function getPortfolio(request: APIRequestContext): Promise<PortfolioView> {
  const res = await request.get("/api/portfolio");
  expect(res.status()).toBe(200);
  return (await res.json()) as PortfolioView;
}

export async function getWatchlistTickers(request: APIRequestContext): Promise<string[]> {
  const res = await request.get("/api/watchlist");
  expect(res.status()).toBe(200);
  const body = (await res.json()) as { watchlist: { ticker: string }[] };
  return body.watchlist.map((w) => w.ticker);
}

export function positionOf(p: PortfolioView, ticker: string): Position | undefined {
  return p.positions.find((pos) => pos.ticker === ticker);
}

/** Load the app and wait until the SSE stream is connected and AAPL has a price. */
export async function openApp(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("connection-status")).toHaveAttribute("data-status", "connected");
  await expect(page.getByTestId("price-AAPL")).toHaveText(/\d/);
}

/** Submit a market order through the trade bar. */
export async function trade(page: Page, side: "buy" | "sell", ticker: string, quantity: number | string): Promise<void> {
  await page.getByTestId("trade-ticker").fill(ticker);
  await page.getByTestId("trade-quantity").fill(String(quantity));
  await page.getByTestId(side === "buy" ? "buy-button" : "sell-button").click();
}

/** Send a chat message and return a locator for the newest assistant message. */
export async function sendChat(page: Page, message: string): Promise<Locator> {
  const assistant = page.locator('[data-testid="chat-message"][data-role="assistant"]');
  const before = await assistant.count();
  await page.getByTestId("chat-input").fill(message);
  await page.getByTestId("chat-send").click();
  await expect(assistant).toHaveCount(before + 1, { timeout: 20_000 });
  await expect(page.getByTestId("chat-loading")).toHaveCount(0);
  return assistant.last();
}
