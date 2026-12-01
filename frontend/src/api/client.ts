/**
 * The single HTTP client for the Django API (D-021: session cookie + CSRF).
 *
 * - Every request sends credentials (same origin in development through the Vite proxy).
 * - Unsafe methods send X-CSRFToken, read from the csrftoken cookie; it is fetched from
 *   GET /auth/csrf when missing. A refusal for a CSRF reason is retried once with a fresh
 *   token (the server refused before doing anything, so that retry is safe).
 * - Nothing is retried automatically after the server may have acted.
 * - Reads (GET) are abandoned after a bounded per-attempt timeout so a request hanging on a
 *   waking backend can be retried (recovery.ts, D-048). Every outcome is reported to the
 *   recovery tracker: transient (unreachable / edge 5xx) or reachable.
 * - A 2xx HTML page (a host's loading page) is a transient failure, never data (D-053).
 * - A 401 notifies the auth layer, which clears protected state.
 */
import { ApiError, isTransient, NetworkError } from "./errors";
import { attemptTimeout, noteReachable, noteTransientFailure } from "./recovery";

const ORIGIN = ((import.meta.env.VITE_API_ORIGIN as string | undefined) ?? "").replace(/\/$/, "");
export const API_BASE = `${ORIGIN}/api/v1`;

export function wsUrl(path: string): string {
  if (ORIGIN) return `${ORIGIN.replace(/^http/, "ws")}/ws/v1${path}`;
  const { protocol, host } = window.location;
  return `${protocol === "https:" ? "wss:" : "ws:"}//${host}/ws/v1${path}`;
}

type Unauthorized = () => void;
let onUnauthorized: Unauthorized | null = null;
export function setUnauthorizedHandler(handler: Unauthorized | null) {
  onUnauthorized = handler;
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

let csrfInFlight: Promise<string> | null = null;
/** Ask the server for a CSRF cookie (also after login, which rotates it). */
export function refreshCsrf(): Promise<string> {
  csrfInFlight ??= fetch(`${API_BASE}/auth/csrf`, { credentials: "include", cache: "no-store" })
    .then(async (r) => {
      const body = (await r.json().catch(() => ({}))) as { csrf_token?: string };
      return readCookie("csrftoken") ?? body.csrf_token ?? "";
    })
    .catch(() => {
      throw new NetworkError();
    })
    .finally(() => {
      csrfInFlight = null;
    });
  return csrfInFlight;
}

async function csrfToken(): Promise<string> {
  return readCookie("csrftoken") ?? (await refreshCsrf());
}

export type QueryValue = string | number | boolean | null | undefined | Array<string | number>;
export type Query = Record<string, QueryValue>;

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  query?: Query;
  body?: unknown;
  form?: FormData;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export function buildUrl(path: string, query?: Query): string {
  const url = `${API_BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)));
    else params.append(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

function isCsrfRefusal(status: number, payload: unknown): boolean {
  if (status !== 403) return false;
  const message = (payload as { error?: { message?: string } } | undefined)?.error?.message ?? "";
  return /csrf/i.test(message);
}

async function parse(response: Response): Promise<unknown> {
  if (response.status === 204 || response.status === 205) return undefined;
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function isEdgePage(response: Response, payload: unknown): boolean {
  return typeof payload === "string" && /text\/html/i.test(response.headers.get("content-type") ?? "");
}

function toApiError(status: number, payload: unknown): ApiError {
  const err = (
    payload as { error?: { code?: string; message?: string; details?: Record<string, unknown> } } | undefined
  )?.error;
  if (err && typeof err.code === "string") {
    return new ApiError(status, err.code, err.message ?? "Request failed.", err.details ?? {});
  }
  return new ApiError(status, status >= 500 ? "server_error" : "http_error", "Request failed.", {}, false);
}

export async function api<T>(path: string, options: RequestOptions = {}, attempt = 0): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  let body: BodyInit | undefined;
  if (options.form) body = options.form;
  else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  if (UNSAFE.has(method)) headers["X-CSRFToken"] = await csrfToken();

  const started = Date.now();
  // Reads get a per-attempt timeout; a state-changing request is never cut short, because
  // the server may still act on it.
  const controller = new AbortController();
  let timedOut = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const callerSignal = options.signal;
  const forwardAbort = () => controller.abort(callerSignal?.reason);
  if (!UNSAFE.has(method)) {
    timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, attemptTimeout(started));
    if (callerSignal?.aborted) forwardAbort();
    else callerSignal?.addEventListener("abort", forwardAbort, { once: true });
  }
  const signal = UNSAFE.has(method) ? callerSignal : controller.signal;

  let response: Response;
  let payload: unknown;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body,
      credentials: "include",
      cache: "no-store",
      signal,
    });
    payload = await parse(response);
  } catch (error) {
    if (!timedOut && error instanceof DOMException && error.name === "AbortError") throw error;
    noteTransientFailure(started);
    throw new NetworkError();
  } finally {
    if (timer) clearTimeout(timer);
    callerSignal?.removeEventListener("abort", forwardAbort);
  }

  if (response.ok && isEdgePage(response, payload)) {
    // A 2xx HTML page is never a UniVox API answer (the API only renders JSON, CSV and
    // files): it is an edge/loading page from a waking host. Treat it as transient instead of
    // handing the HTML to the caller as data (D-053).
    noteTransientFailure(started);
    throw new ApiError(503, "upstream_unavailable", "Request failed.", {}, false);
  }
  if (response.ok) {
    noteReachable();
    return payload as T;
  }
  if (UNSAFE.has(method) && attempt === 0 && isCsrfRefusal(response.status, payload)) {
    await refreshCsrf();
    return api<T>(path, options, 1);
  }
  const error = toApiError(response.status, payload);
  if (isTransient(error)) noteTransientFailure(started);
  else noteReachable();
  if (response.status === 401 && onUnauthorized) onUnauthorized();
  throw error;
}

/** Paginated list envelope used by every DRF list endpoint. */
export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

/**
 * Same-origin path for an API-provided URL (cover images). Refuses anything that is not an
 * http(s) URL under the API base path, so a stored value can never point the browser elsewhere.
 */
export function safeApiUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  try {
    const url = new URL(raw, window.location.origin);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    if (!url.pathname.startsWith("/api/v1/")) return null;
    return `${ORIGIN}${url.pathname}${url.search}`;
  } catch {
    return null;
  }
}
