/**
 * Cold-start recovery (D-048). Render's free web service sleeps when idle; the first
 * requests after a wake-up can hang, time out, or come back from the edge as 502/503/504
 * (or Cloudflare's 52x) before Django answers. Those are *transient infrastructure*
 * failures: safe GET reads are retried with bounded backoff inside one shared recovery
 * window (~100 s from the start of the first failed request). Everything else (4xx
 * answers, Django's own errors, and every state-changing request) is never auto-retried.
 *
 * One window is shared by every query, so parallel reads do not each get their own 100 s,
 * and a manual "Try again" opens a fresh window.
 */
import { useSyncExternalStore } from "react";

import { ApiError, isTransient } from "./errors";

export { isTransient };

export const RECOVERY_WINDOW_MS = 100_000;
/** Longest a single read may wait before it is abandoned and retried. */
export const ATTEMPT_TIMEOUT_MS = 30_000;
const MIN_ATTEMPT_TIMEOUT_MS = 5_000;
/** A failure this long after the previous one starts a new outage (a new window). */
const NEW_OUTAGE_GAP_MS = 60_000;

let outageSince: number | null = null;
let lastFailureAt: number | null = null;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());

/** Record a transient failure of a request that started at `startedAt`. */
export function noteTransientFailure(startedAt: number, now = Date.now()) {
  const fresh = lastFailureAt === null || now - lastFailureAt > NEW_OUTAGE_GAP_MS;
  lastFailureAt = now;
  if (outageSince === null || fresh) {
    outageSince = startedAt;
    notify();
  }
}

/** The application answered (any non-transient response): the outage is over. */
export function noteReachable() {
  lastFailureAt = null;
  if (outageSince !== null) {
    outageSince = null;
    notify();
  }
}

/** Manual retry: start a fresh window. */
export const resetRecovery = noteReachable;

export function recovering(): boolean {
  return outageSince !== null;
}

export function withinRecoveryWindow(now = Date.now()): boolean {
  return outageSince === null || now - outageSince < RECOVERY_WINDOW_MS;
}

/** Per-attempt timeout for a read: never past the end of the window (minimum 5 s). */
export function attemptTimeout(now = Date.now()): number {
  if (outageSince === null) return ATTEMPT_TIMEOUT_MS;
  const left = RECOVERY_WINDOW_MS - (now - outageSince);
  return Math.max(MIN_ATTEMPT_TIMEOUT_MS, Math.min(ATTEMPT_TIMEOUT_MS, left));
}

/**
 * TanStack Query `retry` for reads: transient failures retry while the window lasts;
 * other server errors keep the old policy (two retries); 4xx answers never retry.
 */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (isTransient(error)) return withinRecoveryWindow();
  if (error instanceof ApiError && error.status < 500) return false;
  return failureCount < 2;
}

/** Bounded exponential backoff with jitter: ~1, 2, 4, 8 s, then every ~10 s. */
export function retryDelay(failureCount: number): number {
  const base = Math.min(1000 * 2 ** Math.max(0, failureCount - 1), 10_000);
  return Math.round(base * (0.85 + Math.random() * 0.3));
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** True while some read is waiting for the backend to come back. */
export function useRecovering(): boolean {
  return useSyncExternalStore(subscribe, recovering, () => false);
}

/** Test helper. */
export function __resetRecoveryForTests() {
  outageSince = null;
  lastFailureAt = null;
  notify();
}
