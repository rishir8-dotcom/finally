import { Panel } from "./Panel";
import { formatPercent, formatPrice, formatQuantity, formatSignedUsd, formatUsd, signClass } from "@/lib/format";
import type { Position } from "@/lib/types";

interface PositionsTableProps {
  positions: Position[];
  onSelect?: (ticker: string) => void;
  className?: string;
}

export function PositionsTable({ positions, onSelect, className }: PositionsTableProps) {
  const sorted = [...positions].sort((a, b) => b.market_value - a.market_value);
  return (
    <Panel
      title="Positions"
      className={className}
      aside={<span>{positions.length} open</span>}
      bodyClassName="overflow-auto"
    >
      <table data-testid="positions-table" className="w-full border-collapse text-[13px] whitespace-nowrap [&_td]:px-1.5 [&_th]:px-1.5">
        <thead className="sticky top-0 bg-panel text-[11px] text-faint">
          <tr>
            <th className="py-1 pl-3 text-left font-normal">Symbol</th>
            <th className="py-1 text-right font-normal">Qty</th>
            <th className="py-1 text-right font-normal">Avg cost</th>
            <th className="py-1 text-right font-normal">Last</th>
            <th className="py-1 text-right font-normal">Market value</th>
            <th className="py-1 text-right font-normal">Unrealized P&amp;L</th>
            <th className="py-1 pr-3 text-right font-normal">Change</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((p) => (
            <tr
              key={p.ticker}
              data-testid={`position-row-${p.ticker}`}
              onClick={() => onSelect?.(p.ticker)}
              className="cursor-pointer border-b border-rule/60 hover:bg-raised/60"
            >
              <td className="py-1.5 pl-3 font-semibold">{p.ticker}</td>
              <td className="py-1.5 text-right" data-col="quantity">
                {formatQuantity(p.quantity)}
              </td>
              <td className="py-1.5 text-right text-muted">{formatPrice(p.avg_cost)}</td>
              <td className="py-1.5 text-right">{formatPrice(p.current_price)}</td>
              <td className="py-1.5 text-right">{formatUsd(p.market_value)}</td>
              <td className={`py-1.5 text-right ${signClass(p.unrealized_pnl)}`}>
                {formatSignedUsd(p.unrealized_pnl)}
              </td>
              <td className={`py-1.5 pr-3 text-right ${signClass(p.unrealized_pnl_percent)}`}>
                {formatPercent(p.unrealized_pnl_percent)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {positions.length === 0 ? (
        <p className="px-3 py-4 text-[12px] text-muted">
          No open positions. Use the trade bar or ask the assistant to buy something.
        </p>
      ) : null}
    </Panel>
  );
}
