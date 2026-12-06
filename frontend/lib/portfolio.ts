import type { PortfolioView, Position, PriceMap } from "./types";

/**
 * Re-price a server PortfolioView against the latest SSE prices so the header,
 * positions table and heatmap move between REST refreshes. Positions without a
 * live price keep the server's current_price.
 */
export function revaluePortfolio(view: PortfolioView, prices: PriceMap): PortfolioView {
  const positions: Position[] = view.positions.map((p) => {
    const live = prices[p.ticker]?.price;
    const current = live ?? p.current_price;
    const market_value = p.quantity * current;
    const cost = p.quantity * p.avg_cost;
    const unrealized_pnl = market_value - cost;
    return {
      ...p,
      current_price: current,
      market_value,
      unrealized_pnl,
      unrealized_pnl_percent: cost > 0 ? (unrealized_pnl / cost) * 100 : 0,
    };
  });
  const positions_value = positions.reduce((s, p) => s + p.market_value, 0);
  const unrealized_pnl = positions.reduce((s, p) => s + p.unrealized_pnl, 0);
  return {
    cash_balance: view.cash_balance,
    positions_value,
    total_value: view.cash_balance + positions_value,
    unrealized_pnl,
    positions,
  };
}

export function pnlSign(value: number): "up" | "down" | "flat" {
  // Sub-cent noise counts as flat so a fresh position doesn't read as a loss.
  if (value > 0.005) return "up";
  if (value < -0.005) return "down";
  return "flat";
}
