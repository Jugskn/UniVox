// Same-origin reverse proxy to the Render backend (Phase 7, D-043).
//
// The browser only ever talks to the Cloudflare Pages origin, so the session and CSRF
// cookies are first-party (SameSite=Lax keeps working; no third-party-cookie problems) and
// the WebSocket Origin check sees the Pages origin. BACKEND_ORIGIN (https only) is a Pages
// environment variable; it is never exposed to the browser.

const ALLOWED_PREFIXES = ["/api/v1/", "/ws/v1/"];

/** @returns {Request | null} the upstream request, or null when the proxy must refuse. */
export function buildUpstreamRequest(request, env) {
  const backend = env && env.BACKEND_ORIGIN;
  if (typeof backend !== "string" || !/^https:\/\/[^/]+$/.test(backend)) return null;
  const url = new URL(request.url);
  if (!ALLOWED_PREFIXES.some((p) => url.pathname.startsWith(p))) return null;

  const headers = new Headers(request.headers);
  // Never trust client-supplied forwarding or proxy-trust headers.
  for (const name of [
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-real-ip",
    "x-univox-proxy-secret",
    "x-univox-client-ip",
  ]) {
    headers.delete(name);
  }
  // The backend accepts the client IP only together with this shared secret (D-043), so a
  // request sent straight to the Render host cannot choose its own throttling identity.
  const secret = env.PROXY_SECRET;
  const client = request.headers.get("cf-connecting-ip");
  if (typeof secret === "string" && secret.length >= 32 && client) {
    headers.set("X-Univox-Proxy-Secret", secret);
    headers.set("X-Univox-Client-IP", client);
  }
  headers.set("X-Forwarded-Host", url.host);

  return new Request(new URL(url.pathname + url.search, backend), {
    method: request.method,
    headers,
    body: request.method === "GET" || request.method === "HEAD" ? undefined : request.body,
    redirect: "manual",
    duplex: "half",
  });
}

const NO_STORE = "no-store";

function unavailable(retryAfter) {
  const headers = { "content-type": "application/json", "cache-control": NO_STORE };
  if (retryAfter && /^\d{1,4}$/.test(retryAfter)) headers["retry-after"] = retryAfter;
  return new Response(JSON.stringify({ error: { code: "upstream_unavailable" } }), { status: 503, headers });
}

/**
 * Temporary failures must never be cached or mistaken for application answers (D-053).
 * - A 5xx without a JSON body did not come from Django (every Django error is the JSON
 *   envelope): it is Render's edge answering for a sleeping, waking or restarting service.
 *   It becomes the same `upstream_unavailable` (503) the browser already treats as transient.
 * - Django's own 5xx (JSON envelope, e.g. GENES `genes_quota_exhausted`, `database_unavailable`)
 *   pass through unchanged apart from `Cache-Control: no-store`.
 * - Everything below 500, including a WebSocket 101 with its socket, is returned untouched.
 */
export function finalizeResponse(response) {
  if (response.status < 500) return response;
  const type = response.headers.get("content-type") || "";
  if (!type.toLowerCase().includes("application/json")) {
    return unavailable(response.headers.get("retry-after"));
  }
  const out = new Response(response.body, response);
  out.headers.set("cache-control", NO_STORE);
  return out;
}

export async function proxy({ request, env }) {
  const upstream = buildUpstreamRequest(request, env);
  if (!upstream) return new Response("Not found", { status: 404 });
  let response;
  try {
    // For a WebSocket upgrade the Upgrade headers travel with the request and the 101
    // response (with its socket) is returned unchanged.
    response = await fetch(upstream);
  } catch {
    // Unreachable upstream. Never retried here: the request may be a write.
    return unavailable(null);
  }
  return finalizeResponse(response);
}
