import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { homeFor, safeNext } from "@/auth/guards";
import { apiError, mockFetch } from "@/test/utils";
import { api, buildUrl, safeApiUrl, setUnauthorizedHandler } from "./client";
import { ApiError, NetworkError, errorMessage } from "./errors";

function setCookie(value: string | null) {
  document.cookie =
    value === null
      ? "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/"
      : `csrftoken=${value}; path=/`;
}

describe("api client", () => {
  beforeEach(() => setCookie(null));
  afterEach(() => {
    vi.unstubAllGlobals();
    setUnauthorizedHandler(null);
  });

  it("sends credentials, no-store and the CSRF header on unsafe requests only", async () => {
    setCookie("tok123");
    const { fn, calls } = mockFetch({
      "GET /api/v1/surveys/": { body: { ok: 1 } },
      "POST /api/v1/auth/login": { body: { id: "u" } },
    });
    await api("/surveys/");
    await api("/auth/login", { method: "POST", body: { email: "a" } });
    expect(fn.mock.calls[0]![1]).toMatchObject({ credentials: "include", cache: "no-store" });
    expect(calls[0]!.headers.get("X-CSRFToken")).toBeNull();
    expect(calls[1]!.headers.get("X-CSRFToken")).toBe("tok123");
    expect(calls[1]!.body).toEqual({ email: "a" });
  });

  it("fetches a CSRF token when the cookie is missing", async () => {
    const { calls } = mockFetch({
      "GET /api/v1/auth/csrf": () => {
        setCookie("fresh");
        return { body: { csrf_token: "fresh" } };
      },
      "POST /api/v1/auth/logout": { status: 204 },
    });
    await api("/auth/logout", { method: "POST" });
    expect(calls.map((c) => c.path)).toEqual(["/api/v1/auth/csrf", "/api/v1/auth/logout"]);
    expect(calls[1]!.headers.get("X-CSRFToken")).toBe("fresh");
  });

  it("retries once after a CSRF refusal, never for other errors", async () => {
    setCookie("old");
    let posts = 0;
    mockFetch({
      "GET /api/v1/auth/csrf": () => {
        setCookie("new");
        return { body: { csrf_token: "new" } };
      },
      "POST /api/v1/x/": (req) => {
        posts++;
        return req.headers.get("X-CSRFToken") === "new"
          ? { body: { ok: true } }
          : apiError(403, "permission_denied", "CSRF Failed: CSRF token incorrect.");
      },
      "POST /api/v1/y/": () => {
        posts++;
        return apiError(409, "already_submitted");
      },
    });
    await expect(api("/x/", { method: "POST" })).resolves.toEqual({ ok: true });
    expect(posts).toBe(2);
    await expect(api("/y/", { method: "POST" })).rejects.toMatchObject({
      code: "already_submitted",
      status: 409,
    });
    expect(posts).toBe(3);
  });

  it("normalizes errors and notifies the auth layer on 401", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    mockFetch({
      "GET /api/v1/auth/me": apiError(401, "not_authenticated"),
      "GET /api/v1/v/": apiError(400, "validation_error", "Bad", { title: ["Required."] }),
      "GET /api/v1/t/": apiError(429, "throttled", "Slow", { retry_after_seconds: 120 }),
    });
    await expect(api("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    const e = await api("/v/").catch((x: ApiError) => x);
    expect((e as ApiError).fieldErrors).toEqual({ title: ["Required."] });
    const t = await api("/t/").catch((x: unknown) => x);
    expect(errorMessage(t)).toBe("Too many attempts. Try again in about 2 minutes.");
  });

  it("turns transport failures into NetworkError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    await expect(api("/surveys/")).rejects.toBeInstanceOf(NetworkError);
  });

  it("builds query strings with repeated keys and skips empty values", () => {
    expect(
      buildUrl("/surveys/", { status: ["ACTIVE", "SCHEDULED"], search: "", page: 2, x: undefined }),
    ).toBe("/api/v1/surveys/?status=ACTIVE&status=SCHEDULED&page=2");
  });

  it("only accepts same-API http(s) URLs for covers", () => {
    expect(safeApiUrl("http://evil.example/api/v1/surveys/1/cover/?v=2")).toBe(
      "/api/v1/surveys/1/cover/?v=2",
    );
    expect(safeApiUrl("javascript:alert(1)")).toBeNull();
    expect(safeApiUrl("https://cdn.example/other.png")).toBeNull();
    expect(safeApiUrl(null)).toBeNull();
  });
});

describe("route helpers", () => {
  it("accepts only in-app relative destinations after login", () => {
    expect(safeNext("%2Fsurveys%2F1")).toBe("/surveys/1");
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext("/\\evil")).toBe("/");
    expect(safeNext(null)).toBe("/");
  });
  it("sends each role to its home", () => {
    expect(homeFor(["PARTICIPANT"])).toBe("/");
    expect(homeFor(["PARTICIPANT", "SURVEY_CREATOR"])).toBe("/creator");
    expect(homeFor(["ADMINISTRATOR"])).toBe("/admin");
  });
});
