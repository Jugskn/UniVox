/**
 * Cold-start recovery (D-048): a sleeping backend is waited for within one bounded window,
 * transient failures never look like a signed-out session, and nothing state-changing is
 * replayed.
 */
import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "@/auth/AuthProvider";
import { RequireAuth } from "@/auth/guards";
import { LoginPage } from "@/features/account/LoginPage";
import { participant } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { api } from "./client";
import { ApiError, errorMessage, NetworkError, TRANSIENT_MESSAGE } from "./errors";
import {
  __resetRecoveryForTests,
  isTransient,
  noteTransientFailure,
  RECOVERY_WINDOW_MS,
  recovering,
  retryDelay,
  shouldRetry,
  withinRecoveryWindow,
} from "./recovery";
import { __resetResumeForTests, PROBE_FOR_MS, PROBE_INTERVAL_MS } from "./resume";

function Who() {
  const { me } = useAuth();
  return <p>{me ? `signed in as ${me.email}` : "visitor"}</p>;
}

const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const countOf = (calls: { method: string; path: string }[], method: string, path: string) =>
  calls.filter((c) => c.method === method && c.path === path).length;

describe("cold-start recovery", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
    vi.useFakeTimers({ shouldAdvanceTime: true });
    __resetRecoveryForTests();
    __resetResumeForTests();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("loads immediately when the backend is awake, with no wake-up message", async () => {
    const { calls } = mockFetch({ "GET /api/v1/auth/me": { body: participant } });
    renderApp(<Who />);
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
    expect(screen.queryByText(/Getting UniVox ready/)).not.toBeInTheDocument();
    expect(countOf(calls, "GET", "/api/v1/auth/me")).toBe(1);
  });

  it("waits for a waking backend, then opens a protected route without a login redirect", async () => {
    let failures = 3;
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": () => (failures-- > 0 ? { status: 503 } : { body: participant }),
    });
    renderApp(
      <RequireAuth>
        <p>my responses</p>
      </RequireAuth>,
      { route: "/my-responses", path: "/my-responses" },
    );
    expect(await screen.findByText("Getting UniVox ready…")).toBeInTheDocument();
    await advance(20_000);
    expect(await screen.findByText("my responses")).toBeInTheDocument();
    expect(screen.queryByText("other page")).not.toBeInTheDocument(); // no /login redirect
    expect(countOf(calls, "GET", "/api/v1/auth/me")).toBe(4);
  });

  it("gives up after the bounded window, probes readiness on a bounded schedule, and recovers on manual retry", async () => {
    let up = false;
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": () => (up ? { body: participant } : { status: 502 }),
      "GET /api/v1/health/ready": { status: 503 },
    });
    renderApp(<Who />);
    for (let i = 0; i < 14; i += 1) await advance(10_000);
    expect(await screen.findByText("UniVox is taking longer than usual")).toBeInTheDocument();
    expect(screen.getByText(/keep checking and continue automatically/)).toBeInTheDocument();
    const attempts = countOf(calls, "GET", "/api/v1/auth/me");
    expect(attempts).toBeGreaterThan(3);
    expect(attempts).toBeLessThan(20);
    await advance(PROBE_FOR_MS + 2 * PROBE_INTERVAL_MS);
    // Only the single shared probe ran, on its interval, and it stopped after its bound.
    expect(countOf(calls, "GET", "/api/v1/auth/me")).toBe(attempts);
    const probes = countOf(calls, "GET", "/api/v1/health/ready");
    expect(probes).toBeGreaterThan(5);
    expect(probes).toBeLessThanOrEqual(PROBE_FOR_MS / PROBE_INTERVAL_MS + 1);
    await advance(5 * 60_000);
    expect(countOf(calls, "GET", "/api/v1/health/ready")).toBe(probes);
    expect(screen.getByText(/didn't respond in time/)).toBeInTheDocument();

    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
    expect(countOf(calls, "GET", "/api/v1/auth/me")).toBe(attempts + 1);
  });

  it("continues on its own when the backend becomes ready after the window (slow cold start)", async () => {
    let up = false;
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": () => (up ? { body: participant } : { status: 504 }),
      "GET /api/v1/health/ready": () => (up ? { body: { status: "ok" } } : { status: 503 }),
    });
    renderApp(<Who />);
    for (let i = 0; i < 14; i += 1) await advance(10_000);
    expect(await screen.findByText("UniVox is taking longer than usual")).toBeInTheDocument();
    const attempts = countOf(calls, "GET", "/api/v1/auth/me");
    await advance(2 * PROBE_INTERVAL_MS);
    up = true;
    await advance(PROBE_INTERVAL_MS);
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
    // Exactly one session check after readiness: no retry storm.
    expect(countOf(calls, "GET", "/api/v1/auth/me")).toBe(attempts + 1);
    const probes = countOf(calls, "GET", "/api/v1/health/ready");
    await advance(5 * PROBE_INTERVAL_MS);
    expect(countOf(calls, "GET", "/api/v1/health/ready")).toBe(probes);
  });

  it("does not probe from a hidden tab, and probes at once when the tab is shown again", async () => {
    let hidden = false;
    vi.spyOn(document, "visibilityState", "get").mockImplementation(() => (hidden ? "hidden" : "visible"));
    let up = false;
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": () => (up ? { body: participant } : { status: 502 }),
      "GET /api/v1/health/ready": () => (up ? { body: { status: "ok" } } : { status: 503 }),
    });
    renderApp(<Who />);
    for (let i = 0; i < 14; i += 1) await advance(10_000);
    expect(await screen.findByText("UniVox is taking longer than usual")).toBeInTheDocument();
    hidden = true;
    const probes = countOf(calls, "GET", "/api/v1/health/ready");
    await advance(3 * PROBE_INTERVAL_MS);
    expect(countOf(calls, "GET", "/api/v1/health/ready")).toBe(probes);
    up = true;
    hidden = false;
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it("waits out a database that is still waking without signing the user out", async () => {
    let failures = 2;
    mockFetch({
      "GET /api/v1/auth/me": () =>
        failures-- > 0 ? apiError(503, "database_unavailable", "Starting up.") : { body: participant },
    });
    renderApp(<Who />);
    for (let i = 0; i < 3; i += 1) await advance(5_000);
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
  });

  it("treats a host's HTML loading page with a 2xx as transient, never as data", async () => {
    let served = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        served += 1;
        return served === 1
          ? new Response("<html>waking up</html>", { status: 200, headers: { "Content-Type": "text/html" } })
          : new Response(JSON.stringify(participant), { headers: { "Content-Type": "application/json" } });
      }),
    );
    renderApp(<Who />);
    await advance(2_000);
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
    expect(served).toBe(2);
  });

  it("still signs out on a genuine 401 after an outage", async () => {
    let state: "down" | "gone" = "down";
    mockFetch({
      "GET /api/v1/auth/me": () => (state === "down" ? { status: 502 } : apiError(401, "not_authenticated")),
    });
    renderApp(<Who />);
    await advance(3_000);
    state = "gone";
    for (let i = 0; i < 3; i += 1) await advance(10_000);
    expect(await screen.findByText("visitor")).toBeInTheDocument();
  });

  it("never replays a write that met a waking database", async () => {
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": apiError(401, "not_authenticated"),
      "POST /api/v1/auth/login": apiError(503, "database_unavailable", "Starting up."),
      "GET /api/v1/health/ready": { body: { status: "ok" } },
    });
    renderApp(<LoginPage />, { route: "/login", path: "/login" });
    fireEvent.change(await screen.findByLabelText(/University email/), {
      target: { value: "ana@cmu.edu.ph" },
    });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "pw-123456789" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(TRANSIENT_MESSAGE);
    await advance(PROBE_FOR_MS);
    expect(countOf(calls, "POST", "/api/v1/auth/login")).toBe(1);
  });

  it("keeps a known session when a background refetch hits a transient failure", async () => {
    let down = false;
    mockFetch({ "GET /api/v1/auth/me": () => (down ? { status: 503 } : { body: participant }) });
    const { client } = renderApp(<Who />);
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
    down = true;
    act(() => void client.invalidateQueries({ queryKey: ["auth", "me"] }));
    for (let i = 0; i < 14; i += 1) await advance(10_000);
    expect(screen.getByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
  });

  it("never replays a sign-in that failed transiently and does not call it bad credentials", async () => {
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": apiError(401, "not_authenticated"),
      "POST /api/v1/auth/login": { status: 503 },
    });
    renderApp(<LoginPage />, { route: "/login", path: "/login" });
    fireEvent.change(await screen.findByLabelText(/University email/), {
      target: { value: "ana@cmu.edu.ph" },
    });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "pw-123456789" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(TRANSIENT_MESSAGE);
    await advance(120_000);
    expect(countOf(calls, "POST", "/api/v1/auth/login")).toBe(1);
  });

  it("abandons a hanging read after the per-attempt timeout as a transient failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_, reject) =>
            init.signal?.addEventListener("abort", () => reject(new DOMException("x", "AbortError"))),
          ),
      ),
    );
    const pending = api("/surveys/").catch((e: unknown) => e);
    await advance(31_000);
    expect(await pending).toBeInstanceOf(NetworkError);
  });

  it("still surfaces a caller's own abort as an abort", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_, reject) =>
            init.signal?.addEventListener("abort", () => reject(new DOMException("x", "AbortError"))),
          ),
      ),
    );
    const controller = new AbortController();
    const pending = api("/surveys/", { signal: controller.signal }).catch((e: unknown) => e);
    controller.abort();
    expect(((await pending) as DOMException).name).toBe("AbortError");
  });
});

describe("application errors versus infrastructure failures", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
    __resetRecoveryForTests();
  });
  afterEach(() => vi.unstubAllGlobals());

  const GENES: [number, string][] = [
    [503, "genes_quota_exhausted"],
    [503, "genes_unavailable"],
    [503, "genes_model_unavailable"],
    [502, "genes_invalid_output"],
    [502, "genes_provider_error"],
    [504, "genes_timeout"],
  ];

  it("keeps a structured application error on a gateway status meaningful", () => {
    for (const [status, code] of GENES) {
      const e = new ApiError(status, code, "GENES says why.");
      expect(isTransient(e)).toBe(false);
      expect(errorMessage(e)).toBe("GENES says why.");
    }
  });

  it("parses a structured 503 as the application's answer: no outage, sent once", async () => {
    const { calls } = mockFetch({
      "POST /api/v1/creator/surveys/generate/": apiError(503, "genes_quota_exhausted", "Quota used up."),
    });
    const e = (await api("/creator/surveys/generate/", { method: "POST", body: {} }).catch(
      (x: unknown) => x,
    )) as ApiError;
    expect(e.structured).toBe(true);
    expect(e.code).toBe("genes_quota_exhausted");
    expect(isTransient(e)).toBe(false);
    expect(errorMessage(e)).toBe("Quota used up.");
    expect(recovering()).toBe(false);
    expect(countOf(calls, "POST", "/api/v1/creator/surveys/generate/")).toBe(1);
  });

  it("still treats an edge page or empty body on the same status as a cold start", async () => {
    for (const body of ["<html>Service Unavailable</html>", undefined]) {
      __resetRecoveryForTests();
      const { calls } = mockFetch({ "POST /api/v1/creator/surveys/generate/": { status: 503, body } });
      const e = (await api("/creator/surveys/generate/", { method: "POST", body: {} }).catch(
        (x: unknown) => x,
      )) as ApiError;
      expect(e.structured).toBe(false);
      expect(isTransient(e)).toBe(true);
      expect(errorMessage(e)).toBe(TRANSIENT_MESSAGE);
      expect(recovering()).toBe(true);
      expect(countOf(calls, "POST", "/api/v1/creator/surveys/generate/")).toBe(1); // never replayed
    }
  });

  it("treats the backend's database_unavailable as transient, GENES quota as an application answer", () => {
    expect(isTransient(new ApiError(503, "database_unavailable", "x"))).toBe(true);
    expect(isTransient(new ApiError(503, "genes_quota_exhausted", "x"))).toBe(false);
    expect(errorMessage(new ApiError(503, "database_unavailable", "x"))).toBe(TRANSIENT_MESSAGE);
  });

  it("keeps the explicit upstream_unavailable code transient", () => {
    expect(isTransient(new ApiError(503, "upstream_unavailable", ""))).toBe(true);
  });
});

describe("retry policy", () => {
  beforeEach(() => __resetRecoveryForTests());

  it("treats only unreachable / edge failures as transient", () => {
    expect(isTransient(new NetworkError())).toBe(true);
    for (const s of [502, 503, 504, 522, 524])
      expect(isTransient(new ApiError(s, "server_error", "", {}, false))).toBe(true);
    expect(isTransient(new ApiError(502, "upstream_unavailable", ""))).toBe(true);
    for (const s of [400, 401, 403, 404, 409, 429, 500])
      expect(isTransient(new ApiError(s, "x", ""))).toBe(false);
  });

  it("never retries authentication, authorization or validation answers", () => {
    for (const s of [400, 401, 403, 404, 429]) expect(shouldRetry(0, new ApiError(s, "x", ""))).toBe(false);
    expect(shouldRetry(1, new ApiError(500, "server_error", ""))).toBe(true);
    expect(shouldRetry(2, new ApiError(500, "server_error", ""))).toBe(false);
  });

  it("retries transient failures only inside the window, with bounded backoff", () => {
    const t0 = Date.now();
    noteTransientFailure(t0, t0);
    expect(withinRecoveryWindow(t0 + RECOVERY_WINDOW_MS - 1)).toBe(true);
    expect(withinRecoveryWindow(t0 + RECOVERY_WINDOW_MS)).toBe(false);
    for (let n = 1; n < 30; n += 1) expect(retryDelay(n)).toBeLessThanOrEqual(11_500);
  });
});
