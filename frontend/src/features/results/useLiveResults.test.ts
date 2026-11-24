import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/errors";
import type { ResultsDocument } from "@/api/types";
import { FakeSocket, fakeFactory } from "@/test/fakeSocket";
import { released, withheld } from "@/test/fixtures";
import { useLiveResults, type ResultsFetcher } from "./useLiveResults";

type Deferred = { resolve: (d: ResultsDocument) => void; reject: (e: unknown) => void };

/** A fetcher whose calls the test resolves explicitly, in any order. */
function controlledFetcher() {
  const pending: Deferred[] = [];
  const fetcher: ResultsFetcher = vi.fn(
    () =>
      new Promise<ResultsDocument>((resolve, reject) => {
        pending.push({ resolve, reject });
      }),
  );
  return { fetcher, pending };
}

const subscribed = (extra: object = {}) => ({
  type: "subscribed",
  survey: "s-1",
  status: "ACTIVE",
  results_available: true,
  version: "v1",
  suppressed: false,
  ...extra,
});

function setup(viewerKey = "anon") {
  const ctl = controlledFetcher();
  const onSessionEnded = vi.fn();
  const hook = renderHook(
    (props: { viewerKey: string }) =>
      useLiveResults("s-1", ctl.fetcher, {
        viewerKey: props.viewerKey,
        socketFactory: fakeFactory,
        onSessionEnded,
      }),
    {
      initialProps: { viewerKey },
    },
  );
  return { ...ctl, hook, onSessionEnded };
}

describe("useLiveResults", () => {
  beforeEach(() => FakeSocket.reset());

  it("shows released figures from REST and resyncs on subscribe", async () => {
    const { hook, pending } = setup();
    await act(async () => pending[0]!.resolve(released(7)));
    expect(hook.result.current.doc?.respondents.count).toBe(7);
    act(() => {
      FakeSocket.last().open();
      FakeSocket.last().receive(subscribed());
    });
    expect(pending).toHaveLength(2);
    expect(hook.result.current.connection).toBe("open");
  });

  it("clears figures immediately on a suppressed notice, before refetching", async () => {
    const { hook, pending } = setup();
    await act(async () => pending[0]!.resolve(released(5)));
    act(() => FakeSocket.last().open());
    act(() =>
      FakeSocket.last().receive({ type: "results.changed", survey: "s-1", version: "v2", suppressed: true }),
    );
    expect(hook.result.current.doc).toBeNull();
    await act(async () => pending.at(-1)!.resolve(withheld()));
    expect(hook.result.current.doc?.suppressed).toBe(true);
    expect(hook.result.current.doc?.respondents.count).toBeNull();
  });

  it("treats suppressed: null (results not available to you) as a clear", async () => {
    const { hook, pending } = setup();
    await act(async () => pending[0]!.resolve(released()));
    act(() => FakeSocket.last().open());
    act(() =>
      FakeSocket.last().receive({
        type: "survey.changed",
        survey: "s-1",
        status: "REMOVED",
        results_available: false,
        version: null,
        suppressed: null,
      }),
    );
    expect(hook.result.current.doc).toBeNull();
  });

  it("never lets an older, slower response restore figures that were withheld", async () => {
    const { hook, pending } = setup();
    act(() => FakeSocket.last().open());
    // REST request #0 is in flight; a suppression notice clears and starts request #1.
    act(() =>
      FakeSocket.last().receive({ type: "results.changed", survey: "s-1", version: "v2", suppressed: true }),
    );
    await act(async () => pending.at(-1)!.resolve(withheld()));
    await act(async () => pending[0]!.resolve(released(9))); // stale
    expect(hook.result.current.doc?.suppressed).toBe(true);
    expect(hook.result.current.doc?.respondents.count).toBeNull();
  });

  it("refetches released results after a release notice (4 to 5 respondents)", async () => {
    const { hook, pending } = setup();
    await act(async () => pending[0]!.resolve(withheld()));
    act(() => FakeSocket.last().open());
    act(() =>
      FakeSocket.last().receive({ type: "results.changed", survey: "s-1", version: "v3", suppressed: false }),
    );
    await act(async () => pending.at(-1)!.resolve(released(5)));
    expect(hook.result.current.doc?.suppressed).toBe(false);
    expect(hook.result.current.doc?.respondents.count).toBe(5);
  });

  it("clears figures when the live connection is lost, then revalidates over REST", async () => {
    const { hook, pending } = setup();
    await act(async () => pending[0]!.resolve(released()));
    act(() => FakeSocket.last().open());
    act(() => FakeSocket.last().drop(1006));
    expect(hook.result.current.doc).toBeNull();
    expect(hook.result.current.connection).toBe("reconnecting");
    await act(async () => pending.at(-1)!.resolve(released(8)));
    expect(hook.result.current.doc?.respondents.count).toBe(8);
  });

  it("on 4401 clears, reports the ended session and stops reconnecting", async () => {
    const { hook, pending, onSessionEnded } = setup("u-1");
    await act(async () => pending[0]!.resolve(released()));
    act(() => FakeSocket.last().open());
    act(() => FakeSocket.last().drop(4401));
    expect(hook.result.current.doc).toBeNull();
    expect(onSessionEnded).toHaveBeenCalled();
    expect(hook.result.current.connection).toBe("unauthorized");
  });

  it("maps 403 results_not_available to an unavailable state with its reason", async () => {
    const { hook, pending } = setup();
    await act(async () =>
      pending[0]!.reject(new ApiError(403, "results_not_available", "No", { reason: "after_closing" })),
    );
    expect(hook.result.current.phase).toBe("unavailable");
    expect(hook.result.current.unavailableReason).toBe("after_closing");
    expect(hook.result.current.doc).toBeNull();
  });

  it("restarts from nothing when the viewer changes (logout or account switch)", async () => {
    const { hook, pending } = setup("u-1");
    await act(async () => pending[0]!.resolve(released()));
    const first = FakeSocket.last();
    act(() => first.open());
    hook.rerender({ viewerKey: "anon" });
    await waitFor(() => expect(FakeSocket.instances.length).toBe(2));
    expect(first.closedWith).toBe(1000);
    expect(hook.result.current.doc).toBeNull();
  });

  it("closes the subscription on unmount", () => {
    const { hook } = setup();
    const s = FakeSocket.last();
    act(() => s.open());
    hook.unmount();
    expect(s.closedWith).toBe(1000);
  });

  it("makes no request and opens no socket when the denial is already known", () => {
    const { fetcher } = controlledFetcher();
    const hook = renderHook(() =>
      useLiveResults("s-1", fetcher, {
        viewerKey: "anon",
        socketFactory: fakeFactory,
        knownDenial: "after_closing",
      }),
    );
    expect(fetcher).not.toHaveBeenCalled();
    expect(FakeSocket.instances).toHaveLength(0);
    expect(hook.result.current.phase).toBe("unavailable");
    expect(hook.result.current.unavailableReason).toBe("after_closing");
    expect(hook.result.current.doc).toBeNull();
  });

  it("opens no socket for a card that is passed before the connect delay elapses", () => {
    vi.useFakeTimers();
    try {
      const { fetcher } = controlledFetcher();
      const hook = renderHook(
        (props: { id: string }) =>
          useLiveResults(props.id, fetcher, {
            viewerKey: "anon",
            socketFactory: fakeFactory,
            connectDelayMs: 300,
          }),
        { initialProps: { id: "a" } },
      );
      hook.rerender({ id: "b" });
      hook.rerender({ id: "c" });
      act(() => void vi.advanceTimersByTime(299));
      expect(FakeSocket.instances).toHaveLength(0);
      act(() => void vi.advanceTimersByTime(1));
      expect(FakeSocket.instances).toHaveLength(1);
      expect(FakeSocket.last().url).toContain("/c/");
      hook.unmount();
    } finally {
      vi.useRealTimers();
    }
  });
});
