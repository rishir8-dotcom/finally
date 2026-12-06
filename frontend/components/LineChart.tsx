"use client";

import { useEffect, useRef } from "react";
import { AreaSeries, createChart, type IChartApi, type ISeriesApi } from "lightweight-charts";
import { chartOptions } from "@/lib/chartTheme";
import type { ChartPoint } from "@/lib/chartData";

interface LineChartProps {
  data: ChartPoint[];
  color: string;
  precision?: number;
}

/** Single-series area chart on Lightweight Charts (canvas). */
export function LineChart({ data, color, precision = 2 }: LineChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Area"> | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = createChart(el, chartOptions);
    seriesRef.current = chart.addSeries(AreaSeries, {
      lineColor: color,
      lineWidth: 2,
      topColor: `${color}40`,
      bottomColor: `${color}00`,
      priceLineColor: color,
      crosshairMarkerRadius: 4,
      priceFormat: { type: "price", precision, minMove: 1 / 10 ** precision },
    });
    chartRef.current = chart;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, [color, precision]);

  useEffect(() => {
    seriesRef.current?.setData(data);
    // Show the whole window (since page load / all snapshots) as it grows.
    chartRef.current?.timeScale().fitContent();
  }, [data]);

  return <div ref={containerRef} className="h-full w-full" />;
}
