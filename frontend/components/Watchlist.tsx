"use client";

import { useState, type FormEvent } from "react";
import { Panel } from "./Panel";
import { Sparkline } from "./Sparkline";
import { usePriceFlash } from "@/hooks/usePriceFlash";
import type { PriceHistory } from "@/hooks/usePriceStream";
import { formatPercent, formatPrice, signClass } from "@/lib/format";
import type { PriceMap, PriceUpdate, WatchlistItem } from "@/lib/types";

interface WatchlistProps {
  items: WatchlistItem[];
  prices: PriceMap;
  history: PriceHistory;
  selected: string | null;
  onSelect: (ticker: string) => void;
  onAdd: (ticker: string) => Promise<void>;
  onRemove: (ticker: string) => Promise<void>;
}

export function Watchlist({ items, prices, history, selected, onSelect, onAdd, onRemove }: WatchlistProps) {
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const ticker = draft.trim().toUpperCase();
    if (!ticker) return;
    setBusy(true);
    setError(null);
    try {
      await onAdd(ticker);
      setDraft("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove(ticker: string) {
    setError(null);
    try {
      await onRemove(ticker);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <Panel
      title="Watchlist"
      aside={<span>{items.length} tickers</span>}
      testId="watchlist"
      bodyClassName="flex flex-col"
    >
      <form onSubmit={submit} className="flex shrink-0 gap-1 border-b border-rule p-2">
        <input
          data-testid="watchlist-add-input"
          aria-label="Ticker to add"
          value={draft}
          onChange={(e) => setDraft(e.target.value.toUpperCase())}
          placeholder="Add ticker, e.g. PYPL"
          maxLength={10}
          className="min-w-0 flex-1 border border-rule bg-canvas px-2 py-1 text-[13px] uppercase placeholder:normal-case placeholder:text-faint focus:border-info focus:outline-none"
        />
        <button
          type="submit"
          data-testid="watchlist-add-button"
          disabled={busy || !draft.trim()}
          className="bg-commit px-3 text-[12px] font-semibold text-white hover:bg-commit-hover disabled:opacity-40"
        >
          Add
        </button>
      </form>
      {error ? (
        <p role="alert" className="shrink-0 border-b border-rule px-3 py-1.5 text-[12px] text-down">
          {error}
        </p>
      ) : null}
      <div className="min-h-0 flex-1 overflow-y-auto">
        <table className="w-full border-collapse text-[13px]">
          <thead className="sticky top-0 bg-panel text-[11px] text-faint">
            <tr>
              <th className="py-1 pl-3 text-left font-normal">Symbol</th>
              <th className="py-1 text-right font-normal">Last</th>
              <th className="py-1 text-right font-normal">Day</th>
              <th className="py-1 pr-1 font-normal">
                <span className="sr-only">Since load</span>
              </th>
              <th className="w-6">
                <span className="sr-only">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <WatchlistRow
                key={item.ticker}
                ticker={item.ticker}
                price={prices[item.ticker] ?? item.price}
                ticks={history[item.ticker]}
                selected={selected === item.ticker}
                onSelect={onSelect}
                onRemove={remove}
              />
            ))}
          </tbody>
        </table>
        {items.length === 0 ? (
          <p className="px-3 py-6 text-center text-[12px] text-muted">
            Your watchlist is empty. Add a ticker above to start tracking it.
          </p>
        ) : null}
      </div>
    </Panel>
  );
}

interface RowProps {
  ticker: string;
  price: PriceUpdate | null;
  ticks: PriceHistory[string] | undefined;
  selected: boolean;
  onSelect: (ticker: string) => void;
  onRemove: (ticker: string) => void;
}

export function WatchlistRow({ ticker, price, ticks, selected, onSelect, onRemove }: RowProps) {
  const flashRef = usePriceFlash<HTMLTableCellElement>(price?.timestamp, price?.direction);
  const day = price?.day_change_percent ?? null;

  return (
    <tr
      data-testid={`watchlist-row-${ticker}`}
      aria-selected={selected}
      onClick={() => onSelect(ticker)}
      className={`group cursor-pointer border-b border-rule/60 ${
        selected ? "bg-raised shadow-[inset_2px_0_0_var(--color-accent)]" : "hover:bg-raised/60"
      }`}
    >
      <td className="py-1.5 pl-3">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onSelect(ticker);
          }}
          className={`font-semibold tracking-wide ${selected ? "text-accent" : "text-ink"}`}
        >
          {ticker}
        </button>
      </td>
      <td
        ref={flashRef}
        data-testid={`price-${ticker}`}
        className="flashable px-1 py-1.5 text-right font-medium text-ink"
      >
        {formatPrice(price?.price)}
      </td>
      <td
        className={`py-1.5 text-right text-[12px] ${signClass(day)}`}
        title={day == null ? "No prior close available" : "Change vs. previous close"}
      >
        {formatPercent(day)}
      </td>
      <td className="py-1 pr-1 pl-2">
        <Sparkline ticks={ticks} />
      </td>
      <td className="pr-2 text-right">
        <button
          type="button"
          data-testid={`watchlist-remove-${ticker}`}
          aria-label={`Remove ${ticker} from watchlist`}
          onClick={(e) => {
            e.stopPropagation();
            onRemove(ticker);
          }}
          className="px-1 text-faint opacity-40 group-hover:opacity-100 hover:text-down focus-visible:opacity-100"
        >
          ×
        </button>
      </td>
    </tr>
  );
}
