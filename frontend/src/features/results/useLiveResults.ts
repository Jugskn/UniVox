/**
 * Live, privacy-safe results state for one survey.
 *
 * Rules (docs/API.md "Push updates", D-022, D-029):
 * - Figures come only from REST, which re-authorizes on every call. They are kept in
 *   component memory, never in the query cache or browser storage.
 * - Any notice with `suppressed !== false`, `results_available: false`, a lost connection,
 *   lost access or an ended session clears the figures *first*, then revalidates.
 * - Every request carries a sequence number; clearing bumps it, so a slower, older response
 *   can never bring back figures that have since been withheld (stale/out-of-order guard).
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { wsUrl } from "@/api/client";
import { ApiError } from "@/api/errors";
import type { ResultsDocument } from "@/api/types";
import { ResultsSocket, type ConnectionState, type ServerMessage } from "@/realtime/ResultsSocket";

export type ResultsPhase = "loading" | "ready" | "unavailable" | "error";

export interface LiveResultsState {
  phase: ResultsPhase;
  /** Present only while the latest authoritative answer released results. */
  doc: ResultsDocument | null;
  /** `details.reason` of a 403 results_not_available, or "not_found". */
  unavailableReason: string | null;
  error: unknown;
  connection: ConnectionState;
  /** Time of the last successful REST verification. */
  verifiedAt: Date | null;
  /** Changes whenever figures are cleared, so dependent views (text excerpts) reset. */
  generation: number;
}

export type ResultsFetcher = (surveyId: string, opts: { signal: AbortSignal }) => Promise<ResultsDocument>;

interface Options {
  enabled?: boolean;
  /** The signed-in identity; a change restarts the subscription from scratch. */
  viewerKey: string;
  live?: boolean;
  onSessionEnded?: () => void;
  socketFactory?: (url: string) => WebSocket;
  /**
   * Set when the list data already proves the API would refuse the results (see
   * `resultsKnownDenial`): no REST request and no socket are made, and the panel shows the
   * explanation the API's refusal would carry. The API still decides everything else.
   */
  knownDenial?: string | null;
  /**
   * Wait this long before opening the socket. Quick navigation, React Strict Mode's
   * mount/unmount/mount and fast carousel paging then never open (and abort) a connection.
   */
  connectDelayMs?: number;
}

const initial: LiveResultsState = {
  phase: "loading",
  doc: null,
  unavailableReason: null,
  error: null,
  connection: "idle",
  verifiedAt: null,
  generation: 0,
};

/** Fallback REST revalidation while the socket is down (the API asks for "sparingly"). */
const DISCONNECTED_REVALIDATE_MS = 30_000;

export function useLiveResults(
  surveyId: string | undefined,
  fetcher: ResultsFetcher,
  options: Options,
): LiveResultsState & {
  refresh: () => void;
  retryLive: () => void;
} {
  const {
    enabled = true,
    viewerKey,
    live = true,
    onSessionEnded,
    socketFactory,
    knownDenial = null,
    connectDelayMs = 0,
  } = options;
  const [state, setState] = useState<LiveResultsState>(initial);
  const seq = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const socket = useRef<ResultsSocket | null>(null);
  const fetcherRef = useRef(fetcher);
  const sessionEndedRef = useRef(onSessionEnded);
  useEffect(() => {
    fetcherRef.current = fetcher;
    sessionEndedRef.current = onSessionEnded;
  });

  /** Drop every figure now; in-flight responses become stale. */
  const clear = useCallback(() => {
    seq.current += 1;
    controller.current?.abort();
    controller.current = null;
    setState((s) => (s.doc === null ? s : { ...s, doc: null, generation: s.generation + 1 }));
  }, []);

  const load = useCallback(() => {
    if (!surveyId) return;
    const mine = ++seq.current;
    controller.current?.abort();
    const ac = new AbortController();
    controller.current = ac;
    fetcherRef
      .current(surveyId, { signal: ac.signal })
      .then((doc) => {
        if (mine !== seq.current) return; // superseded or cleared meanwhile
        setState((s) => ({
          ...s,
          phase: "ready",
          doc,
          unavailableReason: null,
          error: null,
          verifiedAt: new Date(),
        }));
      })
      .catch((error: unknown) => {
        if (mine !== seq.current) return;
        if (error instanceof DOMException && error.name === "AbortError") return;
        const unavailable =
          error instanceof ApiError &&
          (error.code === "results_not_available" ||
            error.code === "text_not_public" ||
            error.status === 404);
        setState((s) => ({
          ...s,
          phase: unavailable ? "unavailable" : "error",
          doc: null,
          generation: s.doc ? s.generation + 1 : s.generation,
          unavailableReason: unavailable
            ? error.status === 404
              ? "not_found"
              : String((error as ApiError).details.reason ?? error.code)
            : null,
          error: unavailable ? null : error,
          verifiedAt: unavailable ? new Date() : s.verifiedAt,
        }));
      });
  }, [surveyId]);

  const onMessage = useCallback(
    (message: ServerMessage) => {
      if (message.type === "results.changed") {
        if (message.suppressed !== false) clear();
        load();
        return;
      }
      // subscribed (connect, reconnect, sync) or survey.changed: always resynchronize.
      if (!message.results_available || message.suppressed !== false) clear();
      load();
    },
    [clear, load],
  );

  // Initial load, then the live subscription. Restarts from nothing when the viewer changes.
  useEffect(() => {
    if (!enabled || !surveyId) return;
    if (knownDenial) {
      seq.current += 1;
      setState((s) => ({
        ...initial,
        phase: "unavailable",
        unavailableReason: knownDenial,
        connection: "stopped", // nothing to subscribe to; hides the "connecting" indicator
        verifiedAt: null,
        generation: s.generation + (s.doc ? 1 : 0),
      }));
      return;
    }
    seq.current += 1;
    load();
    if (!live) return () => clear();

    let wasOpen = false;
    const s = new ResultsSocket({
      url: wsUrl(`/surveys/${encodeURIComponent(surveyId)}/results/`),
      createSocket: socketFactory,
      onMessage,
      onState: (connection) => {
        setState((prev) => ({ ...prev, connection }));
        if (connection === "open") {
          wasOpen = true;
          return; // the `subscribed` frame that follows triggers the resync
        }
        if (connection === "unauthorized") {
          clear();
          sessionEndedRef.current?.();
          load();
        } else if (connection === "forbidden") {
          clear();
          load();
        } else if (wasOpen && connection !== "stopped" && connection !== "connecting") {
          // Lost the live feed: never keep presenting figures as current.
          wasOpen = false;
          clear();
          load();
        }
      },
    });
    socket.current = s;
    const starter = connectDelayMs > 0 ? setTimeout(() => s.start(), connectDelayMs) : (s.start(), undefined);
    return () => {
      clearTimeout(starter);
      s.stop();
      socket.current = null;
      clear();
    };
  }, [
    enabled,
    surveyId,
    viewerKey,
    live,
    load,
    clear,
    onMessage,
    socketFactory,
    knownDenial,
    connectDelayMs,
  ]);

  // While live updates are down (but not refused), revalidate sparingly over REST.
  const connection = state.connection;
  useEffect(() => {
    if (!live || !enabled) return;
    if (!["reconnecting", "failed", "offline"].includes(connection)) return;
    const timer = setInterval(() => {
      if (connection === "offline") clear();
      else load();
    }, DISCONNECTED_REVALIDATE_MS);
    return () => clearInterval(timer);
  }, [connection, live, enabled, load, clear]);

  return {
    ...state,
    refresh: load,
    retryLive: () => socket.current?.retryNow(),
  };
}
