/**
 * Client for `ws(s)://<host>/ws/v1/surveys/{id}/results/` (docs/API.md, "Push updates").
 *
 * The socket only carries data-free invalidation notices; figures always come from REST.
 * Behaviour, following the documented reconnect guidance:
 * - exponential backoff from 1 s doubling to 30 s, with jitter, and a bounded number of
 *   consecutive failed attempts (then it stops and waits for a manual retry or `online`);
 * - close 4401 (session ended) and 4403 (access lost) are terminal: no reconnect;
 * - `offline` closes the socket at once; `online` reconnects immediately;
 * - returning to a visible tab reconnects at once, or sends `sync` when still open;
 * - liveness uses the documented `ping`/`pong` frames: no answer within the timeout means
 *   the connection is dead and is replaced.
 * One instance owns at most one WebSocket, so a page never holds duplicate subscriptions.
 */

export type ConnectionState =
  | "idle"
  | "connecting"
  | "open"
  | "reconnecting"
  | "offline"
  | "failed"
  | "unauthorized"
  | "forbidden"
  | "stopped";

export interface SubscribedMessage {
  type: "subscribed" | "survey.changed";
  survey: string;
  status: string;
  results_available: boolean;
  version: string | null;
  suppressed: boolean | null;
}
export interface ResultsChangedMessage {
  type: "results.changed";
  survey: string;
  version: string | null;
  suppressed: boolean | null;
}
export type ServerMessage = SubscribedMessage | ResultsChangedMessage;

export interface ResultsSocketOptions {
  url: string;
  onMessage: (message: ServerMessage) => void;
  onState: (state: ConnectionState) => void;
  createSocket?: (url: string) => WebSocket;
  random?: () => number;
  baseDelayMs?: number;
  maxDelayMs?: number;
  maxAttempts?: number;
  pingIntervalMs?: number;
  pongTimeoutMs?: number;
}

const TERMINAL: ReadonlySet<ConnectionState> = new Set(["unauthorized", "forbidden", "stopped"]);

/** Parses and validates one server frame; anything unexpected is ignored. */
export function parseServerMessage(data: unknown): ServerMessage | "pong" | null {
  if (typeof data !== "string" || data.length > 4096) return null;
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (!value || typeof value !== "object") return null;
  const m = value as Record<string, unknown>;
  const suppressed = m.suppressed === true || m.suppressed === false ? m.suppressed : null;
  const version = typeof m.version === "string" ? m.version : null;
  const survey = typeof m.survey === "string" ? m.survey : "";
  switch (m.type) {
    case "pong":
      return "pong";
    case "results.changed":
      return { type: "results.changed", survey, version, suppressed };
    case "subscribed":
    case "survey.changed":
      return {
        type: m.type,
        survey,
        status: typeof m.status === "string" ? m.status : "",
        results_available: m.results_available === true,
        version,
        suppressed,
      };
    default:
      return null;
  }
}

/** Delay before reconnect attempt `n` (1-based): 1 s, 2 s, 4 s … capped, times 0.5–1.0 jitter. */
export function backoffDelay(n: number, base: number, max: number, random: () => number): number {
  const raw = Math.min(max, base * 2 ** Math.max(0, n - 1));
  return Math.round(raw * (0.5 + random() * 0.5));
}

export class ResultsSocket {
  private ws: WebSocket | null = null;
  private state: ConnectionState = "idle";
  private attempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private pongTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly o: Required<Omit<ResultsSocketOptions, "createSocket">> & {
    createSocket: (url: string) => WebSocket;
  };

  constructor(options: ResultsSocketOptions) {
    this.o = {
      createSocket: (url) => new WebSocket(url),
      random: Math.random,
      baseDelayMs: 1000,
      maxDelayMs: 30_000,
      maxAttempts: 8,
      pingIntervalMs: 25_000,
      pongTimeoutMs: 10_000,
      // An option passed as `undefined` must not replace its default.
      ...Object.fromEntries(Object.entries(options).filter(([, v]) => v !== undefined)),
    } as typeof this.o;
  }

  get connectionState(): ConnectionState {
    return this.state;
  }

  start(): void {
    if (this.state !== "idle" && this.state !== "stopped") return;
    window.addEventListener("online", this.handleOnline);
    window.addEventListener("offline", this.handleOffline);
    document.addEventListener("visibilitychange", this.handleVisibility);
    this.state = "idle";
    if (typeof navigator !== "undefined" && navigator.onLine === false) this.setState("offline");
    else this.connect();
  }

  /** Permanently ends this subscription (navigation, unmount, logout). */
  stop(): void {
    window.removeEventListener("online", this.handleOnline);
    window.removeEventListener("offline", this.handleOffline);
    document.removeEventListener("visibilitychange", this.handleVisibility);
    this.clearTimers();
    this.closeSocket(1000);
    this.setState("stopped");
  }

  /** Manual retry after `failed` (or any non-terminal state). */
  retryNow(): void {
    if (TERMINAL.has(this.state)) return;
    this.attempts = 0;
    this.clearReconnect();
    this.closeSocket(1000);
    this.connect();
  }

  private connect(): void {
    if (TERMINAL.has(this.state)) return;
    this.clearReconnect();
    this.setState(this.attempts > 0 ? "reconnecting" : "connecting");
    let ws: WebSocket;
    try {
      ws = this.o.createSocket(this.o.url);
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;
    ws.onopen = () => {
      if (this.ws !== ws) return;
      this.attempts = 0;
      this.setState("open");
      this.startHeartbeat();
    };
    ws.onmessage = (event: MessageEvent) => {
      if (this.ws !== ws) return;
      this.clearPongTimeout();
      const message = parseServerMessage(event.data);
      if (message && message !== "pong") this.o.onMessage(message);
    };
    ws.onclose = (event: CloseEvent) => {
      if (this.ws !== ws) return; // a socket we already replaced
      this.ws = null;
      this.stopHeartbeat();
      if (TERMINAL.has(this.state)) return;
      if (event.code === 4401) return this.setState("unauthorized");
      if (event.code === 4403) return this.setState("forbidden");
      if (typeof navigator !== "undefined" && navigator.onLine === false) return this.setState("offline");
      this.scheduleReconnect();
    };
    ws.onerror = () => {
      // The close event that follows decides what happens next.
    };
  }

  private scheduleReconnect(): void {
    this.attempts += 1;
    if (this.attempts > this.o.maxAttempts) {
      this.setState("failed");
      return;
    }
    this.setState("reconnecting");
    const delay = backoffDelay(this.attempts, this.o.baseDelayMs, this.o.maxDelayMs, this.o.random);
    this.reconnectTimer = setTimeout(() => this.connect(), delay);
  }

  private send(payload: { type: "ping" | "sync" }): void {
    if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify(payload));
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    this.pingTimer = setInterval(() => {
      this.send({ type: "ping" });
      this.clearPongTimeout();
      this.pongTimer = setTimeout(() => {
        // No reply: treat the connection as dead and replace it.
        const dead = this.ws;
        this.ws = null;
        this.stopHeartbeat();
        dead?.close(4000);
        if (!TERMINAL.has(this.state)) this.scheduleReconnect();
      }, this.o.pongTimeoutMs);
    }, this.o.pingIntervalMs);
  }

  private stopHeartbeat(): void {
    if (this.pingTimer) clearInterval(this.pingTimer);
    this.pingTimer = null;
    this.clearPongTimeout();
  }

  private clearPongTimeout(): void {
    if (this.pongTimer) clearTimeout(this.pongTimer);
    this.pongTimer = null;
  }

  private clearReconnect(): void {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
  }

  private clearTimers(): void {
    this.clearReconnect();
    this.stopHeartbeat();
  }

  private closeSocket(code: number): void {
    const ws = this.ws;
    this.ws = null;
    if (!ws) return;
    if (ws.readyState === 0) {
      // Closing a socket that is still CONNECTING makes the browser log "WebSocket is closed
      // before the connection is established". Detach it (our handlers already ignore
      // replaced sockets) and let it close itself the moment it opens.
      ws.onmessage = ws.onclose = ws.onerror = null;
      ws.onopen = () => ws.close(code);
      return;
    }
    if (ws.readyState === 1) {
      try {
        ws.close(code);
      } catch {
        // already closing
      }
    }
  }

  private setState(next: ConnectionState): void {
    if (this.state === next) return;
    this.state = next;
    this.o.onState(next);
  }

  private handleOnline = () => {
    if (TERMINAL.has(this.state) || this.state === "open" || this.state === "connecting") return;
    this.attempts = 0;
    this.connect();
  };

  private handleOffline = () => {
    if (TERMINAL.has(this.state)) return;
    this.clearTimers();
    this.closeSocket(1000);
    this.setState("offline");
  };

  private handleVisibility = () => {
    if (document.visibilityState !== "visible" || TERMINAL.has(this.state)) return;
    if (this.state === "open") this.send({ type: "sync" });
    else if (this.state === "reconnecting") {
      this.clearReconnect();
      this.connect();
    }
  };
}
