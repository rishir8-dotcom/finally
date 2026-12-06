import { ColorType, CrosshairMode, LineStyle, type DeepPartial, type ChartOptions } from "lightweight-charts";

/** Shared Lightweight Charts options: recessive grid/axes on the panel surface. */
export const chartOptions: DeepPartial<ChartOptions> = {
  autoSize: true,
  layout: {
    background: { type: ColorType.Solid, color: "#121821" },
    textColor: "#8793a6",
    fontSize: 11,
    attributionLogo: false,
  },
  grid: {
    vertLines: { color: "rgba(37, 48, 65, 0.5)" },
    horzLines: { color: "rgba(37, 48, 65, 0.8)" },
  },
  rightPriceScale: { borderColor: "#253041" },
  timeScale: { borderColor: "#253041", timeVisible: true, secondsVisible: true },
  crosshair: {
    mode: CrosshairMode.Magnet,
    vertLine: { color: "#5b6779", style: LineStyle.Dashed, labelBackgroundColor: "#19212c" },
    horzLine: { color: "#5b6779", style: LineStyle.Dashed, labelBackgroundColor: "#19212c" },
  },
};

export const SERIES_BLUE = "#209dd7";
