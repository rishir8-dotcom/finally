"use client";

import { useEffect, useRef, useState } from "react";
import { Panel } from "./Panel";
import { formatPercent, formatSignedUsd, formatUsd } from "@/lib/format";
import { HEAT_CLAMP_PCT, heatColor } from "@/lib/heatColor";
import { pnlSign } from "@/lib/portfolio";
import { squarify } from "@/lib/treemap";
import type { Position } from "@/lib/types";

interface HeatmapProps {
  positions: Position[];
  onSelect?: (ticker: string) => void;
}

/** Treemap: area = portfolio weight (market value), color = unrealized P&L %. */
export function Heatmap({ positions, onSelect }: HeatmapProps) {
  const boxRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });

  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const measure = () => setSize({ w: el.clientWidth, h: el.clientHeight });
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const total = positions.reduce((s, p) => s + Math.max(0, p.market_value), 0);
  const rects = squarify(
    positions.map((p) => ({ value: p.market_value, item: p })),
    size.w,
    size.h,
  );

  return (
    <Panel
      title="Positions heatmap"
      testId="heatmap"
      aside={
        <span className="flex items-center gap-1.5" aria-label="Color scale">
          <span>−{HEAT_CLAMP_PCT}%</span>
          <span
            className="inline-block h-2 w-16"
            style={{
              background: `linear-gradient(to right, ${heatColor(-HEAT_CLAMP_PCT)}, ${heatColor(0)}, ${heatColor(HEAT_CLAMP_PCT)})`,
            }}
          />
          <span>+{HEAT_CLAMP_PCT}%</span>
        </span>
      }
      bodyClassName="relative"
    >
      <div ref={boxRef} className="absolute inset-1">
        {positions.length === 0 ? (
          <p className="p-3 text-[12px] text-muted">No positions yet. Buy a ticker to see it here.</p>
        ) : null}
        {/* Fallback for the first render / no layout (tests): render every cell unsized. */}
        {(rects.length ? rects : positions.map((p) => ({ x: 0, y: 0, w: 0, h: 0, item: p }))).map(
          ({ x, y, w, h, item: p }) => {
            const weight = total > 0 ? (p.market_value / total) * 100 : 0;
            const roomy = w > 64 && h > 40;
            return (
              <button
                type="button"
                key={p.ticker}
                data-testid={`heatmap-cell-${p.ticker}`}
                data-pnl={pnlSign(p.unrealized_pnl)}
                onClick={() => onSelect?.(p.ticker)}
                title={`${p.ticker}: ${formatUsd(p.market_value)} (${weight.toFixed(1)}% of holdings), P&L ${formatSignedUsd(p.unrealized_pnl)} (${formatPercent(p.unrealized_pnl_percent)})`}
                className="absolute flex flex-col items-start justify-start overflow-hidden p-1.5 text-left text-white outline-offset-[-2px] hover:brightness-125"
                style={{
                  left: x + 1,
                  top: y + 1,
                  width: Math.max(0, w - 2),
                  height: Math.max(0, h - 2),
                  background: heatColor(p.unrealized_pnl_percent),
                }}
              >
                <span className="text-[12px] leading-tight font-semibold">{p.ticker}</span>
                {roomy ? (
                  <span className="text-[11px] leading-tight opacity-90">
                    {formatPercent(p.unrealized_pnl_percent)}
                  </span>
                ) : null}
              </button>
            );
          },
        )}
      </div>
    </Panel>
  );
}
