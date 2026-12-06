import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatPanel, describeAction } from "./ChatPanel";
import { mockFetch } from "@/test/fixtures";
import type { ChatMessage } from "@/lib/types";

const history: ChatMessage[] = [
  { id: "1", role: "user", content: "hi", actions: null, created_at: "2026-01-01T00:00:00Z" },
  { id: "2", role: "assistant", content: "Mock: hello!", actions: [], created_at: "2026-01-01T00:00:01Z" },
];

const reply: ChatMessage = {
  id: "4",
  role: "assistant",
  content: "Mock: executing your request.",
  created_at: "2026-01-01T00:00:03Z",
  actions: [
    { type: "trade", ticker: "AAPL", side: "buy", quantity: 5, status: "success", detail: null, price: 190.12 },
    { type: "trade", ticker: "TSLA", side: "buy", quantity: 900, status: "failed", detail: "Insufficient cash", price: null },
    { type: "trade", ticker: "NVDA", side: "buy", quantity: 1, status: "not_attempted", detail: null, price: null },
    { type: "watchlist", ticker: "PYPL", action: "add", status: "success", detail: null },
  ],
};

describe("ChatPanel", () => {
  it("loads prior conversation on mount", async () => {
    mockFetch({ "GET /api/chat": () => ({ json: { messages: history } }) });
    render(<ChatPanel />);
    const msgs = await screen.findAllByTestId("chat-message");
    expect(msgs).toHaveLength(2);
    expect(msgs[0]).toHaveAttribute("data-role", "user");
    expect(msgs[1]).toHaveAttribute("data-role", "assistant");
  });

  it("shows a loading indicator, then the reply with each action result inline", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    const calls = mockFetch({
      "GET /api/chat": () => ({ json: { messages: [] } }),
      "POST /api/chat": () => ({ json: { message: reply } }),
    });
    // Hold the POST until we've asserted the loading state.
    const realFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") await gate;
      return realFetch(input, init);
    }) as typeof fetch;
    const onReply = vi.fn();
    render(<ChatPanel onReply={onReply} />);

    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "buy 5 AAPL" } });
    fireEvent.click(screen.getByTestId("chat-send"));

    expect(await screen.findByTestId("chat-loading")).toBeInTheDocument();
    expect(screen.getByTestId("chat-message")).toHaveTextContent("buy 5 AAPL");
    expect(screen.getByTestId("chat-input")).toHaveValue("");

    release();
    await waitFor(() => expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument());
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ message: "buy 5 AAPL" });

    const actions = screen.getAllByTestId("chat-action");
    expect(actions.map((a) => a.getAttribute("data-status"))).toEqual([
      "success",
      "failed",
      "not_attempted",
      "success",
    ]);
    expect(actions[0]).toHaveTextContent("Bought 5 AAPL at 190.12");
    expect(actions[1]).toHaveTextContent("Insufficient cash");
    expect(actions[2]).toHaveTextContent("not attempted");
    expect(actions[3]).toHaveTextContent("Added PYPL to watchlist");
    expect(onReply).toHaveBeenCalledWith(reply);
  });

  it("renders a delivery error as an assistant message when the request fails", async () => {
    mockFetch({
      "GET /api/chat": () => ({ json: { messages: [] } }),
      "POST /api/chat": () => ({ status: 400, json: { detail: "Message must not be empty" } }),
    });
    render(<ChatPanel />);
    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "x" } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(screen.getAllByTestId("chat-message")).toHaveLength(2));
    expect(screen.getAllByTestId("chat-message")[1]).toHaveTextContent("Message must not be empty");
  });

  it("collapses and keeps the panel hook in the DOM", async () => {
    mockFetch({ "GET /api/chat": () => ({ json: { messages: [] } }) });
    render(<ChatPanel />);
    fireEvent.click(screen.getByLabelText("Collapse assistant"));
    expect(screen.getByTestId("chat-panel")).toHaveAttribute("data-open", "false");
    expect(screen.queryByTestId("chat-input")).not.toBeInTheDocument();
  });
});

describe("describeAction", () => {
  it("describes watchlist failures with the reason", () => {
    expect(
      describeAction({ type: "watchlist", ticker: "ZZZZ", action: "add", status: "failed", detail: "Unknown ticker" }),
    ).toBe("Add ZZZZ to watchlist failed: Unknown ticker");
  });
});
