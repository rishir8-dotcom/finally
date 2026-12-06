"use client";

import { useEffect, useReducer } from "react";
import type { ConnectionStatus, PriceMap } from "@/lib/types";

export interface Tick {
  time: number; // unix seconds
  value: number;
}

export type PriceHistory = Record<string, Tick[]>;

export interface StreamState {
  prices: PriceMap;
  history: PriceHistory;
  status: ConnectionStatus;
}

/** ~10 minutes of 500ms ticks per ticker. */
export const MAX_POINTS = 1200;

type Action = { type: "frame"; prices: PriceMap } | { type: "status"; status: ConnectionStatus };

export const initialStreamState: StreamState = { prices: {}, history: {}, status: "reconnecting" };

export function streamReducer(state: StreamState, action: Action): StreamState {
  if (action.type === "status") {
    return state.status === action.status ? state : { ...state, status: action.status };
  }
  // Each frame is a full snapshot: it replaces prices outright. History only
  // grows for tickers whose timestamp advanced.
  const history: PriceHistory = {};
  for (const [ticker, update] of Object.entries(action.prices)) {
    const prev = state.history[ticker] ?? [];
    const last = prev[prev.length - 1];
    if (last && update.timestamp <= last.time) {
      history[ticker] = prev;
      continue;
    }
    const next = prev.length >= MAX_POINTS ? prev.slice(prev.length - MAX_POINTS + 1) : prev.slice();
    next.push({ time: update.timestamp, value: update.price });
    history[ticker] = next;
  }
  return { prices: action.prices, history, status: "connected" };
}

const RECONNECT_MS = 3000;

/** Single EventSource on /api/stream/prices. */
export function usePriceStream(url = "/api/stream/prices"): StreamState {
  const [state, dispatch] = useReducer(streamReducer, initialStreamState);

  useEffect(() => {
    let source: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;

    const connect = () => {
      source = new EventSource(url);
      source.onopen = () => dispatch({ type: "status", status: "connected" });
      source.onmessage = (event: MessageEvent<string>) => {
        try {
          dispatch({ type: "frame", prices: JSON.parse(event.data) as PriceMap });
        } catch {
          // Ignore malformed frames; the next one replaces state anyway.
        }
      };
      source.onerror = () => {
        if (!source) return;
        if (source.readyState === EventSource.CLOSED) {
          // The browser gave up (e.g. non-200). Retry ourselves.
          dispatch({ type: "status", status: "disconnected" });
          source.close();
          if (!disposed) retry = setTimeout(connect, RECONNECT_MS);
        } else {
          dispatch({ type: "status", status: "reconnecting" });
        }
      };
    };

    connect();
    return () => {
      disposed = true;
      clearTimeout(retry);
      source?.close();
    };
  }, [url]);

  return state;
}
