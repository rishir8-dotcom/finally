import { describe, expect, it } from "vitest";
import { pnlSign, revaluePortfolio } from "./portfolio";
import { squarify } from "./treemap";
import { heatColor } from "./heatColor";
import { thin, toChartPoints } from "./chartData";
import { formatPercent, formatPrice, formatSignedUsd } from "./format";
import { priceUpdate } from "@/test/fixtures";
import type { PortfolioView } from "./types";

const view: PortfolioView = {
  cash_balance: 5000,
  positions_value: 2000,
  total_value: 7000,
  unrealized_pnl: 0,
  positions: [
    { ticker: "AAPL", quantity: 10, avg_cost: 100, current_price: 100, market_value: 1000, unrealized_pnl: 0, unrealized_pnl_percent: 0 },
    { ticker: "TSLA", quantity: 4, avg_cost: 250, current_price: 250, market_value: 1000, unrealized_pnl: 0, unrealized_pnl_percent: 0 },
  ],
};

describe("revaluePortfolio", () => {
  it("re-prices positions from live SSE prices", () => {
    const live = revaluePortfolio(view, { AAPL: priceUpdate("AAPL", 110, 109, 1) });
    const aapl = live.positions.find((p) => p.ticker === "AAPL")!;
    expect(aapl.current_price).toBe(110);
    expect(aapl.market_value).toBe(1100);
    expect(aapl.unrealized_pnl).toBeCloseTo(100);
    expect(aapl.unrealized_pnl_percent).toBeCloseTo(10);
  });

  it("keeps the server price for unpriced tickers and totals correctly", () => {
    const live = revaluePortfolio(view, { AAPL: priceUpdate("AAPL", 90, 91, 1) });
    const tsla = live.positions.find((p) => p.ticker === "TSLA")!;
    expect(tsla.current_price).toBe(250);
    expect(live.positions_value).toBeCloseTo(1900);
    expect(live.total_value).toBeCloseTo(6900);
    expect(live.unrealized_pnl).toBeCloseTo(-100);
    expect(live.cash_balance).toBe(5000);
  });

  it("classifies P&L sign with sub-cent noise as flat", () => {
    expect(pnlSign(1)).toBe("up");
    expect(pnlSign(-1)).toBe("down");
    expect(pnlSign(0.001)).toBe("flat");
  });
});

describe("squarify", () => {
  it("tiles the box with areas proportional to value", () => {
    const rects = squarify(
      [
        { value: 6, item: "a" },
        { value: 3, item: "b" },
        { value: 1, item: "c" },
        { value: 0, item: "zero" },
      ],
      100,
      50,
    );
    expect(rects.map((r) => r.item).sort()).toEqual(["a", "b", "c"]);
    const area = (k: string) => {
      const r = rects.find((x) => x.item === k)!;
      return r.w * r.h;
    };
    expect(area("a")).toBeCloseTo(3000);
    expect(area("b")).toBeCloseTo(1500);
    expect(area("c")).toBeCloseTo(500);
    for (const r of rects) {
      expect(r.x + r.w).toBeLessThanOrEqual(100.0001);
      expect(r.y + r.h).toBeLessThanOrEqual(50.0001);
    }
  });

  it("returns nothing for an empty box", () => {
    expect(squarify([{ value: 1, item: "a" }], 0, 0)).toEqual([]);
  });
});

describe("heatColor", () => {
  it("is neutral gray at zero and diverges to green/red", () => {
    expect(heatColor(0)).toBe("rgb(42, 49, 60)");
    expect(heatColor(5)).toBe("rgb(27, 128, 72)");
    expect(heatColor(-50)).toBe("rgb(176, 52, 56)");
  });
});

describe("chart data", () => {
  it("floors to whole seconds, keeps the last value per second, stays ascending", () => {
    const pts = toChartPoints([
      { time: 100.2, value: 1 },
      { time: 100.7, value: 2 },
      { time: 101.1, value: 3 },
    ]);
    expect(pts.map((p) => p.value)).toEqual([2, 3]);
    expect(pts[1].time - pts[0].time).toBe(1);
  });

  it("thins long series keeping the endpoints", () => {
    const series = Array.from({ length: 1000 }, (_, i) => i);
    const out = thin(series, 10);
    expect(out).toHaveLength(10);
    expect(out[0]).toBe(0);
    expect(out[9]).toBe(999);
  });
});

describe("format", () => {
  it("formats prices, percents and signed dollars", () => {
    expect(formatPrice(1234.5)).toBe("1,234.50");
    expect(formatPrice(0.012345)).toBe("0.01235");
    expect(formatPrice(null)).toBe("—");
    expect(formatPercent(1.234)).toBe("+1.23%");
    expect(formatPercent(-0.5)).toBe("−0.50%");
    expect(formatSignedUsd(-12)).toBe("−$12.00");
    expect(formatPercent(-0.001)).toBe("0.00%");
    expect(formatSignedUsd(-0.001)).toBe("$0.00");
  });
});
