import type { PriceUpdate } from "@/lib/types";

export function priceUpdate(ticker: string, price: number, previous: number, timestamp: number, over: Partial<PriceUpdate> = {}): PriceUpdate {
  return {
    ticker,
    price,
    previous_price: previous,
    timestamp,
    reference_price: 100,
    change: price - previous,
    change_percent: ((price - previous) / previous) * 100,
    direction: price > previous ? "up" : price < previous ? "down" : "flat",
    day_change: price - 100,
    day_change_percent: price - 100,
    ...over,
  };
}

/** Install a fetch mock that answers by "METHOD path". */
export function mockFetch(routes: Record<string, (body: unknown) => { status?: number; json?: unknown }>) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  const fn = async (input: RequestInfo | URL, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const path = String(input);
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path, body });
    const handler = routes[`${method} ${path}`];
    if (!handler) return new Response(JSON.stringify({ detail: "not mocked" }), { status: 404 });
    const { status = 200, json } = handler(body);
    return new Response(status === 204 ? null : JSON.stringify(json ?? {}), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  };
  globalThis.fetch = fn as typeof fetch;
  return calls;
}
