import type { Tick } from "@/hooks/usePriceStream";

interface SparklineProps {
  ticks: Tick[] | undefined;
  width?: number;
  height?: number;
}

/** SVG polyline of ticks since page load; colored by net direction over the window. */
export function Sparkline({ ticks, width = 84, height = 24 }: SparklineProps) {
  if (!ticks || ticks.length < 2) {
    return (
      <svg width={width} height={height} aria-hidden="true">
        <line
          x1={0}
          x2={width}
          y1={height / 2}
          y2={height / 2}
          stroke="var(--color-rule-strong)"
          strokeDasharray="2 3"
        />
      </svg>
    );
  }
  const values = ticks.map((t) => t.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pad = 2;
  const step = (width - pad * 2) / (ticks.length - 1);
  const points = values
    .map((v, i) => {
      const x = pad + i * step;
      const y = pad + (height - pad * 2) * (1 - (v - min) / span);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const first = values[0];
  const last = values[values.length - 1];
  const color = last > first ? "var(--color-up)" : last < first ? "var(--color-down)" : "var(--color-muted)";
  return (
    <svg width={width} height={height} aria-hidden="true" data-points={ticks.length}>
      <polyline
        points={points}
        fill="none"
        stroke={color}
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}
