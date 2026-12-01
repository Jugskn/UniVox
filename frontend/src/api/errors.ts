/** Normalized API errors. The backend contract: {"error": {code, message, details}}. */

export type FieldErrors = Record<string, string[]>;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  /**
   * True when the body was the application's `{"error": {code, ...}}` envelope, i.e. UniVox
   * itself answered. False for bodies from the edge (Render/Cloudflare pages, empty bodies).
   */
  readonly structured: boolean;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
    structured = true,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.structured = structured;
  }

  /** Field-level messages (`details.<field>` lists), flattened to strings. */
  get fieldErrors(): FieldErrors {
    const out: FieldErrors = {};
    for (const [field, value] of Object.entries(this.details)) {
      if (field === "retry_after_seconds") continue;
      const messages = toMessages(value);
      if (messages.length) out[field] = messages;
    }
    return out;
  }

  get retryAfterSeconds(): number | null {
    const v = this.details.retry_after_seconds;
    return typeof v === "number" ? v : null;
  }
}

/** A request that never reached the server, or got no usable answer. */
export class NetworkError extends Error {
  constructor(message = "Can't reach UniVox right now. Check your connection and try again.") {
    super(message);
    this.name = "NetworkError";
  }
}

const TRANSIENT_STATUS = new Set([502, 503, 504, 520, 521, 522, 523, 524]);
/**
 * Codes that name a temporary infrastructure state: the Pages proxy could not reach Render
 * (`upstream_unavailable`), or Django could not reach its database, e.g. while Neon wakes
 * (`database_unavailable`, D-053).
 */
const TRANSIENT_CODES = new Set(["upstream_unavailable", "database_unavailable"]);

/**
 * The backend was unreachable, or the answer came from the edge rather than the
 * application (a sleeping or waking Render service): a temporary infrastructure failure,
 * never an authentication or validation outcome. A structured application error keeps its
 * own meaning even on a gateway status (e.g. GENES `genes_quota_exhausted` is a 503).
 */
export function isTransient(error: unknown): boolean {
  if (error instanceof NetworkError) return true;
  if (error instanceof ApiError) {
    return TRANSIENT_CODES.has(error.code) || (!error.structured && TRANSIENT_STATUS.has(error.status));
  }
  return false;
}

export const TRANSIENT_MESSAGE =
  "UniVox is starting up or briefly unavailable. Please try again in a moment.";

export function toMessages(value: unknown): string[] {
  if (value == null) return [];
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(toMessages);
  if (typeof value === "object") {
    const o = value as Record<string, unknown>;
    if (typeof o.message === "string") return [o.message];
    return Object.values(o).flatMap(toMessages);
  }
  return [String(value)];
}

const FRIENDLY: Record<string, string> = {
  throttled: "Too many attempts. Please wait a moment and try again.",
  not_authenticated: "Please sign in to continue.",
  payload_too_large: "That file or request is too large.",
};

/** A message suitable for showing to people. */
export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (isTransient(error)) return error instanceof NetworkError ? error.message : TRANSIENT_MESSAGE;
  if (error instanceof ApiError) {
    if (error.code === "throttled" && error.retryAfterSeconds) {
      const minutes = Math.ceil(error.retryAfterSeconds / 60);
      return `Too many attempts. Try again in about ${minutes} minute${minutes === 1 ? "" : "s"}.`;
    }
    return FRIENDLY[error.code] ?? (error.message || fallback);
  }
  if (error instanceof NetworkError) return error.message;
  return fallback;
}

export function isApiError(error: unknown, code?: string, status?: number): error is ApiError {
  return (
    error instanceof ApiError &&
    (code === undefined || error.code === code) &&
    (status === undefined || error.status === status)
  );
}
