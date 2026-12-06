// Wire types — mirror the team contract exactly.

export type Direction = "up" | "down" | "flat";

export interface PriceUpdate {
  ticker: string;
  price: number;
  previous_price: number;
  timestamp: number; // unix seconds
  reference_price: number | null;
  change: number;
  change_percent: number;
  direction: Direction;
  day_change: number | null;
  day_change_percent: number | null;
}

export type PriceMap = Record<string, PriceUpdate>;

export interface Position {
  ticker: string;
  quantity: number;
  avg_cost: number;
  current_price: number;
  market_value: number;
  unrealized_pnl: number;
  unrealized_pnl_percent: number; // percent: 0.63 means 0.63%
}

export interface PortfolioView {
  cash_balance: number;
  positions_value: number;
  total_value: number;
  unrealized_pnl: number;
  positions: Position[];
}

export interface Trade {
  id: string;
  ticker: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
  executed_at: string;
}

export interface Snapshot {
  total_value: number;
  recorded_at: string;
}

export interface WatchlistItem {
  ticker: string;
  added_at: string;
  price: PriceUpdate | null;
}

export type ActionStatus = "success" | "failed" | "not_attempted";

export interface TradeAction {
  type: "trade";
  ticker: string;
  side: "buy" | "sell";
  quantity: number;
  status: ActionStatus;
  detail: string | null;
  price: number | null;
}

export interface WatchlistAction {
  type: "watchlist";
  ticker: string;
  action: "add" | "remove";
  status: ActionStatus;
  detail: string | null;
}

export type ChatAction = TradeAction | WatchlistAction;

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  actions: ChatAction[] | null;
  created_at: string;
}

export interface MarketStatus {
  source: "simulator" | "massive";
  mode: "simulated" | "realtime" | "delayed" | "eod" | "starting";
  healthy: boolean;
  last_update: number | null;
  detail: string;
}

export interface Health {
  status: string;
  market: MarketStatus;
}

export type ConnectionStatus = "connected" | "reconnecting" | "disconnected";
