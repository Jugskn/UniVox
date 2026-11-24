// @vitest-environment node
import { describe, expect, it } from "vitest";
import { buildUpstreamRequest } from "./proxy.js";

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

  it("replaces client-supplied forwarding headers with Cloudflare's view", () => {
    const r = buildUpstreamRequest(
      make("/api/v1/health/live", {
        headers: { "x-forwarded-for": "6.6.6.6", "cf-connecting-ip": "203.0.113.9" },
      }),
      env,
    );
    expect(r.headers.get("x-forwarded-for")).toBe("203.0.113.9");
  });

  it("drops a spoofed forwarding header when Cloudflare gives no client IP", () => {
    const r = buildUpstreamRequest(
      make("/api/v1/health/live", { headers: { "x-forwarded-for": "6.6.6.6" } }),
      env,
    );
    expect(r.headers.get("x-forwarded-for")).toBeNull();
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
