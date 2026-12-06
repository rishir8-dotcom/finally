import type {
  ChatMessage,
  Health,
  PortfolioView,
  Snapshot,
  Trade,
  WatchlistItem,
} from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** FastAPI errors are `{detail: string}`; validation errors are `{detail: [{msg}]}`. */
function describeDetail(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : null))
      .filter(Boolean);
    if (msgs.length) return msgs.join("; ");
  }
  return `Request failed (HTTP ${status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check that the backend is running.", 0);
  }
  if (res.status === 204) return undefined as T;
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(describeDetail(body, res.status), res.status);
  return body as T;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  health: () => request<Health>("/api/health"),
  portfolio: () => request<PortfolioView>("/api/portfolio"),
  history: () => request<{ snapshots: Snapshot[] }>("/api/portfolio/history"),
  trade: (ticker: string, quantity: number, side: "buy" | "sell") =>
    request<{ trade: Trade; portfolio: PortfolioView }>(
      "/api/portfolio/trade",
      post({ ticker, quantity, side }),
    ),
  watchlist: () => request<{ watchlist: WatchlistItem[] }>("/api/watchlist"),
  addTicker: (ticker: string) =>
    request<{ ticker: string; added_at: string }>("/api/watchlist", post({ ticker })),
  removeTicker: (ticker: string) =>
    request<void>(`/api/watchlist/${encodeURIComponent(ticker)}`, { method: "DELETE" }),
  chatHistory: () => request<{ messages: ChatMessage[] }>("/api/chat"),
  sendChat: (message: string) => request<{ message: ChatMessage }>("/api/chat", post({ message })),
};
