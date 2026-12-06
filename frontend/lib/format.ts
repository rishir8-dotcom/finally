const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatUsd(value: number): string {
  return usd.format(value);
}

/** Prices: cents at $1+, 4 significant figures below (matches backend rounding). */
export function formatPrice(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  if (Math.abs(value) >= 1) {
    return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return value.toPrecision(4);
}

/** Sign of a value as it will display at `digits` decimals ("−0.00" never shows). */
function displaySign(value: number, digits: number): string {
  const rounded = Number(value.toFixed(digits));
  return rounded > 0 ? "+" : rounded < 0 ? "−" : "";
}

export function formatSignedUsd(value: number): string {
  return displaySign(value, 2) + usd.format(Math.abs(value));
}

export function formatPercent(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${displaySign(value, digits)}${Math.abs(value).toFixed(digits)}%`;
}

export function formatQuantity(value: number): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

/** Tailwind text class for the sign of a number. */
export function signClass(value: number | null | undefined): string {
  if (value == null || Math.abs(value) < 0.005) return "text-muted";
  return value > 0 ? "text-up" : "text-down";
}
