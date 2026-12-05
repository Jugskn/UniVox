// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildUpstreamRequest, finalizeResponse, proxy } from "./proxy.js";

const env = { BACKEND_ORIGIN: "https://univox-api.onrender.com" };
const make = (path, init = {}) => new Request(`https://univox.pages.dev${path}`, init);

describe("Pages proxy", () => {
  it("maps /api/v1 paths and queries to the backend over HTTPS", () => {
    const r = buildUpstreamRequest(make("/api/v1/surveys/?page=2"), env);
    expect(r.url).toBe("https://univox-api.onrender.com/api/v1/surveys/?page=2");
  });

  it("keeps the browser Origin (CSRF and WebSocket origin checks use it)", () => {
    const r = buildUpstreamRequest(
      make("/api/v1/auth/login", {
        method: "POST",
        body: "{}",
        headers: { origin: "https://univox.pages.dev", cookie: "csrftoken=a" },
      }),
      env,
    );
    expect(r.headers.get("origin")).toBe("https://univox.pages.dev");
    expect(r.headers.get("cookie")).toBe("csrftoken=a");
  });

  const secretEnv = { ...env, PROXY_SECRET: "p".repeat(40) };

  it("authenticates the client IP to the backend with the shared secret", () => {
    const r = buildUpstreamRequest(
      make("/api/v1/health/live", { headers: { "cf-connecting-ip": "203.0.113.9" } }),
      secretEnv,
    );
    expect(r.headers.get("x-univox-client-ip")).toBe("203.0.113.9");
    expect(r.headers.get("x-univox-proxy-secret")).toBe("p".repeat(40));
  });

  it("discards client-supplied forwarding and trust headers", () => {
    const r = buildUpstreamRequest(
      make("/api/v1/health/live", {
        headers: {
          "x-forwarded-for": "6.6.6.6",
          "x-univox-client-ip": "6.6.6.6",
          "x-univox-proxy-secret": "guess",
        },
      }),
      env,
    );
    expect(r.headers.get("x-forwarded-for")).toBeNull();
    expect(r.headers.get("x-univox-client-ip")).toBeNull();
    expect(r.headers.get("x-univox-proxy-secret")).toBeNull();
  });

  it("sends no trust headers when the secret is missing or short", () => {
    const r = buildUpstreamRequest(
      make("/api/v1/health/live", { headers: { "cf-connecting-ip": "203.0.113.9" } }),
      { ...env, PROXY_SECRET: "short" },
    );
    expect(r.headers.get("x-univox-proxy-secret")).toBeNull();
  });

  it("refuses other paths, a missing backend, and a non-HTTPS backend", () => {
    expect(buildUpstreamRequest(make("/admin/"), env)).toBeNull();
    expect(buildUpstreamRequest(make("/api/v1/x"), {})).toBeNull();
    expect(buildUpstreamRequest(make("/api/v1/x"), { BACKEND_ORIGIN: "http://x.test" })).toBeNull();
    expect(buildUpstreamRequest(make("/api/v1/x"), { BACKEND_ORIGIN: "https://x.test/path" })).toBeNull();
  });

  it("maps WebSocket paths", () => {
    const r = buildUpstreamRequest(
      make("/ws/v1/surveys/1/results/", { headers: { upgrade: "websocket" } }),
      env,
    );
    expect(r.url).toBe("https://univox-api.onrender.com/ws/v1/surveys/1/results/");
    expect(r.headers.get("upgrade")).toBe("websocket");
  });
});

describe("Pages proxy responses (D-053)", () => {
  afterEach(() => vi.unstubAllGlobals());

  const call = (path, init) => proxy({ request: make(path, init), env });

  it("turns an unreachable upstream into a non-cacheable upstream_unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("connect failed")));
    const r = await call("/api/v1/auth/me");
    expect(r.status).toBe(503);
    expect(r.headers.get("cache-control")).toBe("no-store");
    expect(await r.json()).toEqual({ error: { code: "upstream_unavailable" } });
  });

  it("never retries a write itself (one upstream call)", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("reset"));
    vi.stubGlobal("fetch", fetchMock);
    const r = await call("/api/v1/surveys/1/responses/", { method: "POST", body: "{}" });
    expect(r.status).toBe(503);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("normalizes Render's own HTML 502/503 pages and keeps a sane Retry-After", () => {
    const html = new Response("<html>waking</html>", {
      status: 502,
      headers: { "content-type": "text/html", "cache-control": "public, max-age=60", "retry-after": "10" },
    });
    const r = finalizeResponse(html);
    expect(r.status).toBe(503);
    expect(r.headers.get("cache-control")).toBe("no-store");
    expect(r.headers.get("retry-after")).toBe("10");
  });

  it("passes Django's structured 5xx (e.g. GENES) through, uncacheable", async () => {
    const body = { error: { code: "genes_quota_exhausted", message: "GENES is busy." } };
    const r = finalizeResponse(
      new Response(JSON.stringify(body), {
        status: 503,
        headers: { "content-type": "application/json", "retry-after": "300" },
      }),
    );
    expect(r.status).toBe(503);
    expect(r.headers.get("retry-after")).toBe("300");
    expect(r.headers.get("cache-control")).toBe("no-store");
    expect(await r.json()).toEqual(body);
  });

  it("returns ordinary answers untouched, cookies included", () => {
    const ok = new Response("{}", {
      status: 200,
      headers: { "content-type": "application/json", "set-cookie": "sessionid=x; Secure; HttpOnly" },
    });
    expect(finalizeResponse(ok)).toBe(ok);
    const unauthorized = new Response("{}", { status: 401, headers: { "content-type": "application/json" } });
    expect(finalizeResponse(unauthorized)).toBe(unauthorized);
  });
});
