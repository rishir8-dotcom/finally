"use client";

import { useMemo } from "react";
import { LineChart } from "./LineChart";
import { toChartPoints } from "@/lib/chartData";
import { SERIES_BLUE } from "@/lib/chartTheme";
import { formatPercent, formatPrice, formatSignedUsd, signClass } from "@/lib/format";
import type { Tick } from "@/hooks/usePriceStream";
import type { PriceUpdate } from "@/lib/types";

interface MainChartProps {
  ticker: string | null;
  price: PriceUpdate | null;
  ticks: Tick[] | undefined;
}

export function MainChart({ ticker, price, ticks }: MainChartProps) {
  const data = useMemo(() => toChartPoints(ticks ?? []), [ticks]);
  const day = price?.day_change ?? null;
  const dayPct = price?.day_change_percent ?? null;

  return (
    <section
      data-testid="main-chart"
      data-ticker={ticker ?? ""}
      className="flex min-h-0 min-w-0 flex-1 flex-col border border-rule bg-panel"
    >
      <header className="flex shrink-0 flex-wrap items-end gap-x-4 gap-y-1 border-b border-rule px-4 pt-2 pb-2">
        <h2 className="text-[26px] leading-none font-bold tracking-tight text-accent">{ticker ?? "—"}</h2>
        <span className="text-[22px] leading-none font-semibold text-ink">{formatPrice(price?.price)}</span>
        <span className={`text-[13px] leading-none ${signClass(day)}`}>
          {day == null ? "No prior close" : `${formatSignedUsd(day)} (${formatPercent(dayPct)}) today`}
        </span>
        <span className="ml-auto text-[11px] leading-none text-faint">
          {data.length > 1 ? `${data.length} points since page load` : "Waiting for ticks"}
        </span>
      </header>
      <div className="relative min-h-0 flex-1">
        {ticker ? (
          <LineChart data={data} color={SERIES_BLUE} />
        ) : (
          <p className="p-6 text-[13px] text-muted">Select a ticker in the watchlist to chart it.</p>
        )}
      </div>
    </section>
  );
}
