"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ChatPanel } from "./ChatPanel";
import { Header } from "./Header";
import { Heatmap } from "./Heatmap";
import { MainChart } from "./MainChart";
import { PnlChart } from "./PnlChart";
import { PositionsTable } from "./PositionsTable";
import { TradeBar } from "./TradeBar";
import { Watchlist } from "./Watchlist";
import { usePriceStream } from "@/hooks/usePriceStream";
import { api } from "@/lib/api";
import { revaluePortfolio } from "@/lib/portfolio";
import type { MarketStatus, PortfolioView, Snapshot, WatchlistItem } from "@/lib/types";

const HISTORY_REFRESH_MS = 30_000;
const PORTFOLIO_REFRESH_MS = 15_000;
const HEALTH_REFRESH_MS = 15_000;

export function Terminal() {
  const { prices, history, status } = usePriceStream();
  const [portfolio, setPortfolio] = useState<PortfolioView | null>(null);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [market, setMarket] = useState<MarketStatus | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [tradeTicker, setTradeTicker] = useState("");

  const refreshPortfolio = useCallback(
    () => api.portfolio().then(setPortfolio).catch(() => undefined),
    [],
  );
  const refreshHistory = useCallback(
    () =>
      api
        .history()
        .then((r) => setSnapshots(r.snapshots))
        .catch(() => undefined),
    [],
  );
  const refreshWatchlist = useCallback(
    () =>
      api
        .watchlist()
        .then((r) => {
          setWatchlist(r.watchlist);
          const first = r.watchlist[0]?.ticker ?? null;
          setSelected((s) => s ?? first);
          setTradeTicker((t) => t || first || "");
        })
        .catch(() => undefined),
    [],
  );
  const refreshHealth = useCallback(
    () =>
      api
        .health()
        .then((h) => setMarket(h.market))
        .catch(() => setMarket(null)),
    [],
  );

  useEffect(() => {
    refreshPortfolio();
    refreshHistory();
    refreshWatchlist();
    refreshHealth();
    const timers = [
      setInterval(refreshHistory, HISTORY_REFRESH_MS),
      setInterval(refreshPortfolio, PORTFOLIO_REFRESH_MS),
      setInterval(refreshHealth, HEALTH_REFRESH_MS),
    ];
    return () => timers.forEach(clearInterval);
  }, [refreshPortfolio, refreshHistory, refreshWatchlist, refreshHealth]);

  const live = useMemo(() => (portfolio ? revaluePortfolio(portfolio, prices) : null), [portfolio, prices]);
  const costBasis = useMemo(
    () => (portfolio ? portfolio.positions.reduce((s, p) => s + p.quantity * p.avg_cost, 0) : 0),
    [portfolio],
  );

  const select = useCallback((ticker: string) => {
    setSelected(ticker);
    setTradeTicker(ticker);
  }, []);

  const addTicker = useCallback(
    async (ticker: string) => {
      await api.addTicker(ticker);
      await refreshWatchlist();
    },
    [refreshWatchlist],
  );

  const removeTicker = useCallback(
    async (ticker: string) => {
      await api.removeTicker(ticker);
      setWatchlist((w) => w.filter((i) => i.ticker !== ticker));
      await refreshWatchlist();
    },
    [refreshWatchlist],
  );

  const trade = useCallback(
    async (ticker: string, quantity: number, side: "buy" | "sell") => {
      const result = await api.trade(ticker, quantity, side);
      setPortfolio(result.portfolio);
      void refreshHistory();
      return result.trade;
    },
    [refreshHistory],
  );

  const afterChat = useCallback(() => {
    void refreshPortfolio();
    void refreshWatchlist();
    void refreshHistory();
  }, [refreshPortfolio, refreshWatchlist, refreshHistory]);

  const selectedPrice = selected
    ? (prices[selected] ?? watchlist.find((w) => w.ticker === selected)?.price ?? null)
    : null;

  return (
    <div className="flex h-full min-h-[640px] flex-col">
      <Header
        totalValue={live?.total_value ?? null}
        cash={live?.cash_balance ?? null}
        unrealizedPnl={live?.unrealized_pnl ?? null}
        costBasis={costBasis}
        connection={status}
        market={market}
      />
      <div className="flex min-h-0 flex-1">
        <main className="grid min-h-0 min-w-0 flex-1 grid-cols-[minmax(260px,300px)_minmax(0,1fr)] gap-1 p-1 xl:grid-cols-[320px_minmax(0,1fr)]">
          <Watchlist
            items={watchlist}
            prices={prices}
            history={history}
            selected={selected}
            onSelect={select}
            onAdd={addTicker}
            onRemove={removeTicker}
          />
          {/* Fills the viewport on desktop; scrolls instead of crushing panels on smaller screens. */}
          <div className="flex min-h-0 min-w-0 flex-col gap-1 overflow-y-auto">
            <div className="flex min-h-[260px] flex-[1.15] flex-col">
              <MainChart
              ticker={selected}
              price={selectedPrice}
              ticks={selected ? history[selected] : undefined}
              />
            </div>
            <TradeBar ticker={tradeTicker} onTickerChange={setTradeTicker} onTrade={trade} />
            <div className="grid min-h-[220px] flex-1 auto-rows-[minmax(220px,1fr)] grid-cols-1 gap-1 md:grid-cols-2 xl:grid-cols-[1fr_1fr_1.25fr]">
              <Heatmap positions={live?.positions ?? []} onSelect={select} />
              <PnlChart snapshots={snapshots} />
              <PositionsTable
                positions={live?.positions ?? []}
                onSelect={select}
                className="md:col-span-2 xl:col-span-1"
              />
            </div>
          </div>
        </main>
        <ChatPanel onReply={afterChat} />
      </div>
    </div>
  );
}
