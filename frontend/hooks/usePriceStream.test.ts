import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MAX_POINTS, initialStreamState, streamReducer, usePriceStream } from "./usePriceStream";
import { priceUpdate } from "@/test/fixtures";

class FakeEventSource {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 2;
  static instances: FakeEventSource[] = [];
  readyState = FakeEventSource.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  close() {
    this.closed = true;
    this.readyState = FakeEventSource.CLOSED;
  }
}

describe("streamReducer", () => {
  it("replaces prices each frame and accumulates history on new timestamps", () => {
    let s = streamReducer(initialStreamState, {
      type: "frame",
      prices: { AAPL: priceUpdate("AAPL", 190, 190, 1), MSFT: priceUpdate("MSFT", 400, 400, 1) },
    });
    s = streamReducer(s, { type: "frame", prices: { AAPL: priceUpdate("AAPL", 191, 190, 2) } });
    expect(Object.keys(s.prices)).toEqual(["AAPL"]); // replaced, not merged
    expect(s.history.AAPL.map((t) => t.value)).toEqual([190, 191]);
    s = streamReducer(s, { type: "frame", prices: { AAPL: priceUpdate("AAPL", 191, 190, 2) } });
    expect(s.history.AAPL).toHaveLength(2); // same timestamp, no new point
    expect(s.status).toBe("connected");
  });

  it("caps history length", () => {
    let s = initialStreamState;
    for (let i = 1; i <= MAX_POINTS + 5; i++) {
      s = streamReducer(s, { type: "frame", prices: { A: priceUpdate("A", i, i, i) } });
    }
    expect(s.history.A).toHaveLength(MAX_POINTS);
    expect(s.history.A.at(-1)!.value).toBe(MAX_POINTS + 5);
  });
});

describe("usePriceStream", () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    vi.stubGlobal("EventSource", FakeEventSource);
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("opens one EventSource and tracks connection state", () => {
    const { result, unmount } = renderHook(() => usePriceStream());
    expect(FakeEventSource.instances).toHaveLength(1);
    const es = FakeEventSource.instances[0];
    expect(es.url).toBe("/api/stream/prices");
    expect(result.current.status).toBe("reconnecting");

    act(() => es.onopen!());
    expect(result.current.status).toBe("connected");

    act(() => es.onmessage!({ data: JSON.stringify({ AAPL: priceUpdate("AAPL", 190, 189, 1) }) }));
    expect(result.current.prices.AAPL.price).toBe(190);

    act(() => es.onerror!()); // still CONNECTING: browser is retrying
    expect(result.current.status).toBe("reconnecting");

    es.readyState = FakeEventSource.CLOSED;
    act(() => es.onerror!());
    expect(result.current.status).toBe("disconnected");
    act(() => vi.advanceTimersByTime(3000));
    expect(FakeEventSource.instances).toHaveLength(2); // manual reconnect

    unmount();
    expect(FakeEventSource.instances[1].closed).toBe(true);
  });
});
