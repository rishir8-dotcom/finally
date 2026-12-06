import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useState } from "react";
import { TradeBar } from "./TradeBar";
import { Heatmap } from "./Heatmap";
import { PositionsTable } from "./PositionsTable";
import { Header } from "./Header";
import { ApiError, api } from "@/lib/api";
import { mockFetch } from "@/test/fixtures";
import type { Position } from "@/lib/types";

function Harness({ onTrade }: { onTrade: Parameters<typeof TradeBar>[0]["onTrade"] }) {
  const [ticker, setTicker] = useState("AAPL");
  return <TradeBar ticker={ticker} onTickerChange={setTicker} onTrade={onTrade} />;
}

describe("TradeBar", () => {
  it("submits buy/sell with the parsed quantity", async () => {
    const onTrade = vi.fn().mockResolvedValue({
      id: "t", ticker: "AAPL", side: "sell", quantity: 2.5, price: 190, executed_at: "",
    });
    render(<Harness onTrade={onTrade} />);
    fireEvent.change(screen.getByTestId("trade-quantity"), { target: { value: "2.5" } });
    fireEvent.click(screen.getByTestId("sell-button"));
    expect(onTrade).toHaveBeenCalledWith("AAPL", 2.5, "sell");
    expect(await screen.findByText("Sold 2.5 AAPL at 190.00")).toBeInTheDocument();
  });

  it("shows the server's error detail", async () => {
    render(<Harness onTrade={vi.fn().mockRejectedValue(new ApiError("Insufficient cash: need $9,500.00", 400))} />);
    fireEvent.change(screen.getByTestId("trade-quantity"), { target: { value: "50" } });
    fireEvent.click(screen.getByTestId("buy-button"));
    expect(await screen.findByTestId("trade-error")).toHaveTextContent("Insufficient cash: need $9,500.00");
  });

  it("validates quantity locally", () => {
    const onTrade = vi.fn();
    render(<Harness onTrade={onTrade} />);
    fireEvent.change(screen.getByTestId("trade-quantity"), { target: { value: "-1" } });
    fireEvent.click(screen.getByTestId("buy-button"));
    expect(onTrade).not.toHaveBeenCalled();
    expect(screen.getByTestId("trade-error")).toHaveTextContent("greater than zero");
  });
});

describe("api client", () => {
  it("surfaces FastAPI detail strings as ApiError", async () => {
    mockFetch({ "POST /api/portfolio/trade": () => ({ status: 409, json: { detail: "AAPL has no price yet" } }) });
    await expect(api.trade("AAPL", 1, "buy")).rejects.toMatchObject({ message: "AAPL has no price yet", status: 409 });
  });

  it("treats 204 as success", async () => {
    mockFetch({ "DELETE /api/watchlist/AAPL": () => ({ status: 204 }) });
    await expect(api.removeTicker("AAPL")).resolves.toBeUndefined();
  });
});

const positions: Position[] = [
  { ticker: "AAPL", quantity: 10, avg_cost: 100, current_price: 110, market_value: 1100, unrealized_pnl: 100, unrealized_pnl_percent: 10 },
  { ticker: "TSLA", quantity: 2, avg_cost: 250, current_price: 200, market_value: 400, unrealized_pnl: -100, unrealized_pnl_percent: -20 },
  { ticker: "V", quantity: 1, avg_cost: 300, current_price: 300, market_value: 300, unrealized_pnl: 0, unrealized_pnl_percent: 0 },
];

describe("portfolio display", () => {
  it("heatmap tiles carry the P&L sign", () => {
    render(<Heatmap positions={positions} />);
    expect(screen.getByTestId("heatmap-cell-AAPL")).toHaveAttribute("data-pnl", "up");
    expect(screen.getByTestId("heatmap-cell-TSLA")).toHaveAttribute("data-pnl", "down");
    expect(screen.getByTestId("heatmap-cell-V")).toHaveAttribute("data-pnl", "flat");
  });

  it("positions table shows each position's numbers, largest first", () => {
    render(<PositionsTable positions={positions} />);
    const rows = screen.getAllByTestId(/^position-row-/);
    expect(rows.map((r) => r.getAttribute("data-testid"))).toEqual([
      "position-row-AAPL",
      "position-row-TSLA",
      "position-row-V",
    ]);
    expect(rows[0]).toHaveTextContent("$1,100.00");
    expect(rows[0]).toHaveTextContent("+$100.00");
    expect(rows[1]).toHaveTextContent("−20.00%");
  });

  it("header shows totals and connection state", () => {
    render(
      <Header
        totalValue={10123.45}
        cash={8000}
        unrealizedPnl={123.45}
        costBasis={2000}
        connection="reconnecting"
        market={{ source: "simulator", mode: "simulated", healthy: true, last_update: null, detail: "" }}
      />,
    );
    expect(screen.getByTestId("total-value")).toHaveTextContent("$10,123.45");
    expect(screen.getByTestId("cash-balance")).toHaveTextContent("$8,000.00");
    expect(screen.getByTestId("connection-status")).toHaveAttribute("data-status", "reconnecting");
    expect(screen.getByTestId("market-mode")).toHaveTextContent("Simulated market");
  });
});
