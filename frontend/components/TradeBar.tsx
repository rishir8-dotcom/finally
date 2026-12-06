"use client";

import { useState, type FormEvent } from "react";
import { formatPrice, formatQuantity } from "@/lib/format";
import type { Trade } from "@/lib/types";

interface TradeBarProps {
  ticker: string;
  onTickerChange: (ticker: string) => void;
  onTrade: (ticker: string, quantity: number, side: "buy" | "sell") => Promise<Trade>;
}

/** Market orders only: instant fill at the current price. */
export function TradeBar({ ticker, onTickerChange, onTrade }: TradeBarProps) {
  const [quantity, setQuantity] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<string | null>(null);

  async function place(side: "buy" | "sell") {
    const symbol = ticker.trim().toUpperCase();
    const qty = Number(quantity);
    setConfirmation(null);
    if (!symbol) return setError("Enter a ticker symbol.");
    if (!quantity.trim() || !Number.isFinite(qty) || qty <= 0) {
      return setError("Enter a quantity greater than zero.");
    }
    setBusy(true);
    setError(null);
    try {
      const trade = await onTrade(symbol, qty, side);
      setConfirmation(
        `${trade.side === "buy" ? "Bought" : "Sold"} ${formatQuantity(trade.quantity)} ${trade.ticker} at ${formatPrice(trade.price)}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void place("buy");
  };

  return (
    <form
      onSubmit={onSubmit}
      aria-label="Trade"
      className="flex shrink-0 flex-wrap items-center gap-2 border border-rule bg-panel px-3 py-2"
    >
      <span className="text-[12px] font-semibold text-muted">Trade</span>
      <input
        data-testid="trade-ticker"
        aria-label="Ticker"
        value={ticker}
        onChange={(e) => onTickerChange(e.target.value.toUpperCase())}
        placeholder="Ticker"
        maxLength={10}
        className="w-24 border border-rule bg-canvas px-2 py-1 text-[13px] font-semibold uppercase placeholder:font-normal placeholder:normal-case placeholder:text-faint focus:border-info focus:outline-none"
      />
      <input
        data-testid="trade-quantity"
        aria-label="Quantity"
        inputMode="decimal"
        value={quantity}
        onChange={(e) => setQuantity(e.target.value)}
        placeholder="Shares"
        className="w-24 border border-rule bg-canvas px-2 py-1 text-right text-[13px] placeholder:text-faint focus:border-info focus:outline-none"
      />
      <button
        type="button"
        data-testid="buy-button"
        disabled={busy}
        onClick={() => place("buy")}
        className="bg-commit px-4 py-1 text-[13px] font-semibold text-white hover:bg-commit-hover disabled:opacity-40"
      >
        Buy
      </button>
      <button
        type="button"
        data-testid="sell-button"
        disabled={busy}
        onClick={() => place("sell")}
        className="border border-commit px-4 py-1 text-[13px] font-semibold text-ink hover:bg-commit/30 disabled:opacity-40"
      >
        Sell
      </button>
      <span className="min-w-0 flex-1 truncate text-[12px]" aria-live="polite">
        {error ? (
          <span data-testid="trade-error" role="alert" className="text-down">
            {error}
          </span>
        ) : confirmation ? (
          <span className="text-up">{confirmation}</span>
        ) : (
          <span className="text-faint">Market order, fills instantly at the last price.</span>
        )}
      </span>
    </form>
  );
}
