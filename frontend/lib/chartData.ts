import type { UTCTimestamp } from "lightweight-charts";

export interface ChartPoint {
  time: UTCTimestamp;
  value: number;
}

/**
 * Lightweight Charts renders timestamps as UTC and needs strictly ascending
 * whole seconds. Shift into the viewer's local zone, floor to the second, and
 * keep the last value for each second.
 */
export function toChartPoints(points: { time: number; value: number }[]): ChartPoint[] {
  const out: ChartPoint[] = [];
  for (const p of points) {
    const offset = new Date(p.time * 1000).getTimezoneOffset() * 60;
    const t = Math.floor(p.time) - offset;
    const last = out[out.length - 1];
    if (last && t < last.time) continue;
    if (last && t === last.time) {
      last.value = p.value;
    } else {
      out.push({ time: t as UTCTimestamp, value: p.value });
    }
  }
  return out;
}

/** Evenly thin a long series to at most `max` points, always keeping first and last. */
export function thin<T>(points: T[], max: number): T[] {
  if (points.length <= max || max < 2) return points;
  const step = (points.length - 1) / (max - 1);
  const out: T[] = [];
  for (let i = 0; i < max; i++) out.push(points[Math.round(i * step)]);
  return out;
}

export function isoToSeconds(iso: string): number {
  return Date.parse(iso) / 1000;
}
