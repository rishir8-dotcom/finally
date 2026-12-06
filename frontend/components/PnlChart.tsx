"use client";

import { useMemo } from "react";
import { LineChart } from "./LineChart";
import { Panel } from "./Panel";
import { isoToSeconds, thin, toChartPoints } from "@/lib/chartData";
import { SERIES_BLUE } from "@/lib/chartTheme";
import { formatSignedUsd, signClass } from "@/lib/format";
import type { Snapshot } from "@/lib/types";

/** A day of 30s snapshots is ~2900 points; thin long histories for the canvas. */
const MAX_PNL_POINTS = 1500;

interface PnlChartProps {
  snapshots: Snapshot[];
}

/** Total portfolio value over time, from portfolio_snapshots. */
export function PnlChart({ snapshots }: PnlChartProps) {
  const data = useMemo(
    () =>
      thin(
        toChartPoints(snapshots.map((s) => ({ time: isoToSeconds(s.recorded_at), value: s.total_value }))),
        MAX_PNL_POINTS,
      ),
    [snapshots],
  );
  const change = snapshots.length > 1 ? snapshots[snapshots.length - 1].total_value - snapshots[0].total_value : null;

  return (
    <Panel
      title="Portfolio value"
      testId="pnl-chart"
      aside={
        change == null ? (
          <span>{snapshots.length} snapshot{snapshots.length === 1 ? "" : "s"}</span>
        ) : (
          <span className={signClass(change)}>{formatSignedUsd(change)} over period</span>
        )
      }
      bodyClassName="relative"
    >
      <div data-points={data.length} className="absolute inset-0">
        {data.length > 0 ? (
          <LineChart data={data} color={SERIES_BLUE} />
        ) : (
          <p className="p-4 text-[12px] text-muted">Snapshots are recorded every 30 seconds and after each trade.</p>
        )}
      </div>
    </Panel>
  );
}
