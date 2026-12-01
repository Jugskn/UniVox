/**
 * Automatic resume after a long cold start (D-053).
 *
 * The D-048 window (~100 s) bounds how long each read keeps retrying. When it runs out, the
 * reads stop and show "Try again". A Render wake-up plus a Neon wake-up can outlast that window.
 * Without this module the page would then stay on the error until someone clicked.
 *
 * - One shared probe, never one per query: `GET /health/ready` (no cookies, no session) every
 *   20 s while the tab is visible, for at most 5 minutes after the first give-up. It probes at
 *   once when the tab becomes visible again or the browser comes back online.
 * - When the backend answers ready, the window is reset and only the *active* queries that
 *   failed for a transient reason are refetched (the session check included), so the page
 *   continues on its own.
 * - Reads only. Mutations are never touched or replayed.
 * - After 5 minutes it stops; the manual "Try again" remains.
 */
import type { QueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

import { API_BASE } from "./client";
import { isTransient } from "./errors";
import { resetRecovery } from "./recovery";

export const PROBE_INTERVAL_MS = 20_000;
export const PROBE_FOR_MS = 5 * 60_000;
const PROBE_TIMEOUT_MS = 15_000;

let client: QueryClient | null = null;
let active = false;
let startedAt = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
let probing = false;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());

function visible(): boolean {
  return typeof document === "undefined" || document.visibilityState !== "hidden";
}

function schedule(ms: number) {
  clearTimeout(timer);
  timer = setTimeout(() => void tick(), ms);
}

function stop() {
  clearTimeout(timer);
  timer = undefined;
  if (active) {
    active = false;
    notify();
  }
}

async function ready(): Promise<boolean> {
  const controller = new AbortController();
  const t = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  try {
    const response = await fetch(`${API_BASE}/health/ready`, {
      headers: { Accept: "application/json" },
      credentials: "omit",
      cache: "no-store",
      signal: controller.signal,
    });
    return response.ok && (response.headers.get("content-type") ?? "").includes("application/json");
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}

async function tick() {
  if (!active || probing) return;
  if (Date.now() - startedAt > PROBE_FOR_MS) return stop();
  if (!visible()) return schedule(PROBE_INTERVAL_MS); // no probing in a hidden tab
  probing = true;
  const ok = await ready();
  probing = false;
  if (!active) return;
  if (!ok) return schedule(PROBE_INTERVAL_MS);
  stop();
  resetRecovery();
  void client?.refetchQueries({
    type: "active",
    predicate: (q) => q.state.status === "error" && isTransient(q.state.error),
  });
}

/** A read gave up on a transient failure: start the shared probe (no-op if already running). */
export function startResume(now = Date.now()) {
  if (active || !client) return;
  active = true;
  startedAt = now;
  notify();
  schedule(PROBE_INTERVAL_MS);
}

/** Wire the probe to a query client. Returns the cleanup. */
export function installResume(queryClient: QueryClient): () => void {
  client = queryClient;
  const unsubscribeCache = queryClient.getQueryCache().subscribe((event) => {
    if (event.type === "updated" && event.action.type === "error" && isTransient(event.action.error)) {
      startResume();
    }
  });
  const wake = () => {
    if (active && visible()) schedule(0);
  };
  document.addEventListener("visibilitychange", wake);
  window.addEventListener("online", wake);
  return () => {
    unsubscribeCache();
    document.removeEventListener("visibilitychange", wake);
    window.removeEventListener("online", wake);
    stop();
    if (client === queryClient) client = null;
  };
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** True while UniVox is checking on its own whether the backend is back. */
export function useResuming(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => active,
    () => false,
  );
}

/** Test helper. */
export function __resetResumeForTests() {
  stop();
  probing = false;
}
