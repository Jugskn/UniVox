import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FakeSocket, fakeFactory } from "@/test/fakeSocket";
import { backoffDelay, parseServerMessage, ResultsSocket, type ConnectionState } from "./ResultsSocket";

function make(extra: Partial<ConstructorParameters<typeof ResultsSocket>[0]> = {}) {
  const states: ConnectionState[] = [];
  const messages: unknown[] = [];
  const s = new ResultsSocket({
    url: "ws://x/ws/v1/surveys/s-1/results/",
    createSocket: fakeFactory,
    onMessage: (m) => messages.push(m),
    onState: (st) => states.push(st),
    random: () => 1,
    ...extra,
  });
  return { s, states, messages };
}

describe("ResultsSocket", () => {
  beforeEach(() => {
    FakeSocket.reset();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("uses the native WebSocket when createSocket is passed as undefined (regression)", () => {
    const native = vi.fn(function (this: unknown, url: string) {
      return new FakeSocket(url);
    });
    vi.stubGlobal("WebSocket", native);
    const { s } = make({ createSocket: undefined });
    s.start();
    expect(native).toHaveBeenCalledTimes(1);
    s.stop();
  });

  it("connects, opens and forwards validated messages only", () => {
    const { s, states, messages } = make();
    s.start();
    expect(states).toEqual(["connecting"]);
    FakeSocket.last().open();
    FakeSocket.last().receive({
      type: "subscribed",
      survey: "s-1",
      status: "ACTIVE",
      results_available: true,
      version: "v1",
      suppressed: false,
    });
    FakeSocket.last().receive("not json");
    FakeSocket.last().receive({ type: "evil", payload: 1 });
    FakeSocket.last().receive({ type: "pong" });
    expect(states).toContain("open");
    expect(messages).toHaveLength(1);
    s.stop();
  });

  it("reconnects with exponential backoff and stops after the attempt limit", () => {
    const { s, states } = make({ maxAttempts: 3 });
    s.start();
    FakeSocket.last().drop();
    expect(states.at(-1)).toBe("reconnecting");
    vi.advanceTimersByTime(999);
    expect(FakeSocket.instances).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.instances).toHaveLength(2);
    FakeSocket.last().drop();
    vi.advanceTimersByTime(2000);
    expect(FakeSocket.instances).toHaveLength(3);
    FakeSocket.last().drop();
    vi.advanceTimersByTime(4000);
    FakeSocket.last().drop();
    expect(states.at(-1)).toBe("failed");
    vi.advanceTimersByTime(120_000);
    expect(FakeSocket.instances).toHaveLength(4); // no infinite loop
    s.retryNow();
    expect(FakeSocket.instances).toHaveLength(5);
    s.stop();
  });

  it("never calls close() on a socket that is still connecting (no browser warning)", () => {
    const { s } = make();
    s.start();
    const ws = FakeSocket.last();
    ws.close = vi.fn();
    s.stop();
    expect(ws.close).not.toHaveBeenCalled();
    ws.readyState = 1;
    ws.onopen?.(); // it closes itself the moment it opens
    expect(ws.close).toHaveBeenCalledWith(1000);
  });

  it("ignores messages from a socket stopped while connecting", () => {
    const { s, messages } = make();
    s.start();
    const ws = FakeSocket.last();
    s.stop();
    ws.receive({ type: "results.changed", survey: "s-1", version: "v", suppressed: false });
    expect(messages).toHaveLength(0);
  });

  it("resets the backoff after a successful open", () => {
    const { s } = make();
    s.start();
    FakeSocket.last().drop();
    vi.advanceTimersByTime(1000);
    FakeSocket.last().open();
    FakeSocket.last().drop();
    vi.advanceTimersByTime(1000);
    expect(FakeSocket.instances).toHaveLength(3);
    s.stop();
  });

  it.each([
    [4401, "unauthorized"],
    [4403, "forbidden"],
  ] as const)("treats close %i as terminal (%s)", (code, state) => {
    const { s, states } = make();
    s.start();
    FakeSocket.last().open();
    FakeSocket.last().drop(code);
    expect(states.at(-1)).toBe(state);
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.instances).toHaveLength(1);
    s.stop();
  });

  it("goes offline at once and reconnects immediately when back online", () => {
    const { s, states } = make();
    s.start();
    FakeSocket.last().open();
    window.dispatchEvent(new Event("offline"));
    expect(states.at(-1)).toBe("offline");
    expect(FakeSocket.instances[0]!.closedWith).toBe(1000);
    window.dispatchEvent(new Event("online"));
    expect(FakeSocket.instances).toHaveLength(2);
    s.stop();
  });

  it("replaces a connection that stops answering pings", () => {
    const { s, states } = make({ pingIntervalMs: 1000, pongTimeoutMs: 500 });
    s.start();
    FakeSocket.last().open();
    vi.advanceTimersByTime(1000);
    expect(FakeSocket.instances[0]!.sent).toContain(JSON.stringify({ type: "ping" }));
    vi.advanceTimersByTime(500);
    expect(states.at(-1)).toBe("reconnecting");
    s.stop();
  });

  it("stop() closes the socket and never reconnects", () => {
    const { s, states } = make();
    s.start();
    FakeSocket.last().open();
    s.stop();
    FakeSocket.instances[0]!.drop();
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.instances).toHaveLength(1);
    expect(states.at(-1)).toBe("stopped");
  });
});

describe("helpers", () => {
  it("backoff doubles to the cap with jitter between 50% and 100%", () => {
    expect(backoffDelay(1, 1000, 30_000, () => 1)).toBe(1000);
    expect(backoffDelay(3, 1000, 30_000, () => 1)).toBe(4000);
    expect(backoffDelay(10, 1000, 30_000, () => 1)).toBe(30_000);
    expect(backoffDelay(3, 1000, 30_000, () => 0)).toBe(2000);
  });

  it("parses only documented message types and normalizes suppressed", () => {
    expect(
      parseServerMessage(
        JSON.stringify({ type: "results.changed", survey: "s", version: "v", suppressed: true }),
      ),
    ).toEqual({
      type: "results.changed",
      survey: "s",
      version: "v",
      suppressed: true,
    });
    expect(parseServerMessage(JSON.stringify({ type: "results.changed", suppressed: "nope" }))).toMatchObject(
      { suppressed: null },
    );
    expect(parseServerMessage("{")).toBeNull();
    expect(parseServerMessage(JSON.stringify({ type: "other" }))).toBeNull();
    expect(parseServerMessage("x".repeat(5000))).toBeNull();
  });
});
