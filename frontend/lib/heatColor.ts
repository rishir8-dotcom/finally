/**
 * Diverging P&L color: neutral gray at 0%, saturating to green (profit) or
 * red (loss) at ±CLAMP percent. Two hues, gray midpoint — never a rainbow.
 */
const NEUTRAL = [42, 49, 60]; // #2a313c
const GAIN = [27, 128, 72]; // #1b8048
const LOSS = [176, 52, 56]; // #b03438
export const HEAT_CLAMP_PCT = 5;

export function heatColor(pnlPercent: number): string {
  const t = Math.max(-1, Math.min(1, pnlPercent / HEAT_CLAMP_PCT));
  const pole = t >= 0 ? GAIN : LOSS;
  const k = Math.abs(t);
  const mix = NEUTRAL.map((n, i) => Math.round(n + (pole[i] - n) * k));
  return `rgb(${mix[0]}, ${mix[1]}, ${mix[2]})`;
}
