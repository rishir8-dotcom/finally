import { formatPercent, formatSignedUsd, formatUsd, signClass } from "@/lib/format";
import type { ConnectionStatus, MarketStatus } from "@/lib/types";

interface HeaderProps {
  totalValue: number | null;
  cash: number | null;
  unrealizedPnl: number | null;
  costBasis: number;
  connection: ConnectionStatus;
  market: MarketStatus | null;
}

const CONNECTION: Record<ConnectionStatus, { color: string; label: string }> = {
  connected: { color: "bg-up", label: "Live" },
  reconnecting: { color: "bg-accent animate-pulse-dot", label: "Reconnecting" },
  disconnected: { color: "bg-down", label: "Disconnected" },
};

const MODE_LABEL: Record<MarketStatus["mode"], string> = {
  simulated: "Simulated market",
  realtime: "Real-time",
  delayed: "15-min delayed",
  eod: "End-of-day prices",
  starting: "Starting…",
};

export function Header({ totalValue, cash, unrealizedPnl, costBasis, connection, market }: HeaderProps) {
  const conn = CONNECTION[connection];
  const pnlPct = unrealizedPnl != null && costBasis > 0 ? (unrealizedPnl / costBasis) * 100 : null;

  return (
    <header className="flex h-14 shrink-0 items-center gap-6 border-b border-rule bg-panel px-4">
      <div className="flex items-baseline gap-1.5 pr-2">
        <span className="text-[18px] font-bold tracking-tight text-accent">FinAlly</span>
        <span className="hidden text-[11px] text-faint xl:inline">AI trading workstation</span>
      </div>

      <dl className="flex min-w-0 flex-1 items-center gap-6">
        <div className="flex flex-col">
          <dt className="text-[11px] text-faint">Portfolio value</dt>
          <dd data-testid="total-value" className="text-[20px] leading-6 font-semibold text-ink">
            {totalValue == null ? "—" : formatUsd(totalValue)}
          </dd>
        </div>
        <div className="flex flex-col">
          <dt className="text-[11px] text-faint">Cash</dt>
          <dd data-testid="cash-balance" className="text-[15px] leading-6 font-medium text-ink">
            {cash == null ? "—" : formatUsd(cash)}
          </dd>
        </div>
        <div className="hidden flex-col sm:flex">
          <dt className="text-[11px] text-faint">Unrealized P&amp;L</dt>
          <dd className={`text-[15px] leading-6 font-medium ${signClass(unrealizedPnl)}`}>
            {unrealizedPnl == null ? "—" : formatSignedUsd(unrealizedPnl)}
            {pnlPct != null ? <span className="ml-1.5 text-[12px]">{formatPercent(pnlPct)}</span> : null}
          </dd>
        </div>
      </dl>

      <div className="flex items-center gap-3 text-[12px]">
        <span
          data-testid="market-mode"
          data-mode={market?.mode ?? "unknown"}
          title={market?.detail || undefined}
          className={`border px-2 py-0.5 ${
            market && !market.healthy ? "border-down/60 text-down" : "border-info/50 text-info"
          }`}
        >
          {market ? MODE_LABEL[market.mode] ?? market.mode : "Market: unknown"}
        </span>
        <span
          data-testid="connection-status"
          data-status={connection}
          role="status"
          aria-label={`Price stream: ${conn.label}`}
          title={`Price stream: ${conn.label}`}
          className="flex items-center gap-1.5 text-muted"
        >
          <span className={`inline-block h-2.5 w-2.5 rounded-full ${conn.color}`} />
          <span className="hidden md:inline">{conn.label}</span>
        </span>
      </div>
    </header>
  );
}
