import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Watchlist, WatchlistRow } from "./Watchlist";
import { ApiError } from "@/lib/api";
import { FLASH_HOLD_MS } from "@/hooks/usePriceFlash";
import { priceUpdate } from "@/test/fixtures";
import type { PriceUpdate } from "@/lib/types";

function renderRow(price: PriceUpdate | null) {
  const ui = (p: PriceUpdate | null) => (
    <table>
      <tbody>
        <WatchlistRow ticker="AAPL" price={p} ticks={undefined} selected={false} onSelect={() => {}} onRemove={() => {}} />
      </tbody>
    </table>
  );
  const utils = render(ui(price));
  return { ...utils, update: (p: PriceUpdate) => utils.rerender(ui(p)) };
}

describe("price flash", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("does not flash on the first price", () => {
    renderRow(priceUpdate("AAPL", 191, 190, 1));
    const cell = screen.getByTestId("price-AAPL");
    expect(cell).toHaveTextContent("191.00");
    expect(cell).not.toHaveClass("flash-up");
  });

  it("flashes green on an uptick, then clears so the CSS transition fades it", () => {
    const { update } = renderRow(priceUpdate("AAPL", 190, 190, 1));
    update(priceUpdate("AAPL", 191, 190, 2));
    const cell = screen.getByTestId("price-AAPL");
    expect(cell).toHaveClass("flashable", "flash-up");
    act(() => vi.advanceTimersByTime(FLASH_HOLD_MS + 1));
    expect(cell).not.toHaveClass("flash-up");
    expect(cell).toHaveClass("flashable");
  });

  it("flashes red on a downtick", () => {
    const { update } = renderRow(priceUpdate("AAPL", 190, 190, 1));
    update(priceUpdate("AAPL", 189, 190, 2));
    expect(screen.getByTestId("price-AAPL")).toHaveClass("flash-down");
  });

  it("does not flash on a flat tick or a repeated timestamp", () => {
    const { update } = renderRow(priceUpdate("AAPL", 190, 189, 1));
    update(priceUpdate("AAPL", 190, 190, 2));
    expect(screen.getByTestId("price-AAPL")).not.toHaveClass("flash-up", "flash-down");
    update(priceUpdate("AAPL", 191, 190, 2));
    expect(screen.getByTestId("price-AAPL")).not.toHaveClass("flash-up");
  });
});

describe("Watchlist", () => {
  const items = [
    { ticker: "AAPL", added_at: "2026-01-01T00:00:00Z", price: priceUpdate("AAPL", 190, 189, 1) },
    { ticker: "MSFT", added_at: "2026-01-01T00:00:00Z", price: null },
  ];

  function setup(over: Partial<Parameters<typeof Watchlist>[0]> = {}) {
    const props = {
      items,
      prices: {},
      history: {},
      selected: "AAPL",
      onSelect: vi.fn(),
      onAdd: vi.fn().mockResolvedValue(undefined),
      onRemove: vi.fn().mockResolvedValue(undefined),
      ...over,
    };
    render(<Watchlist {...props} />);
    return props;
  }

  it("renders a row per ticker, preferring live SSE prices", () => {
    setup({ prices: { MSFT: priceUpdate("MSFT", 420.5, 420, 5) } });
    expect(screen.getByTestId("watchlist-row-AAPL")).toBeInTheDocument();
    expect(screen.getByTestId("price-AAPL")).toHaveTextContent("190.00");
    expect(screen.getByTestId("price-MSFT")).toHaveTextContent("420.50");
    expect(screen.getByTestId("watchlist-row-AAPL")).toHaveAttribute("aria-selected", "true");
  });

  it("shows day change %, and a dash when there is no prior close", () => {
    setup({
      prices: { MSFT: priceUpdate("MSFT", 420, 420, 5, { day_change_percent: null, day_change: null }) },
    });
    expect(screen.getByTestId("watchlist-row-AAPL")).toHaveTextContent("+90.00%");
    expect(screen.getByTestId("watchlist-row-MSFT")).toHaveTextContent("—");
  });

  it("selects a ticker on click", () => {
    const props = setup();
    fireEvent.click(screen.getByTestId("watchlist-row-MSFT"));
    expect(props.onSelect).toHaveBeenCalledWith("MSFT");
  });

  it("adds an upper-cased ticker and clears the input", async () => {
    const props = setup();
    const input = screen.getByTestId("watchlist-add-input");
    fireEvent.change(input, { target: { value: " pypl" } });
    fireEvent.click(screen.getByTestId("watchlist-add-button"));
    await waitFor(() => expect(props.onAdd).toHaveBeenCalledWith("PYPL"));
    await waitFor(() => expect(input).toHaveValue(""));
  });

  it("shows the server's reason when adding fails", async () => {
    setup({ onAdd: vi.fn().mockRejectedValue(new ApiError("PYPL is already in the watchlist", 409)) });
    fireEvent.change(screen.getByTestId("watchlist-add-input"), { target: { value: "PYPL" } });
    fireEvent.click(screen.getByTestId("watchlist-add-button"));
    expect(await screen.findByRole("alert")).toHaveTextContent("PYPL is already in the watchlist");
  });

  it("removes without selecting the row", async () => {
    const props = setup();
    fireEvent.click(screen.getByTestId("watchlist-remove-MSFT"));
    await waitFor(() => expect(props.onRemove).toHaveBeenCalledWith("MSFT"));
    expect(props.onSelect).not.toHaveBeenCalled();
  });
});
