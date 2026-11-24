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

export async function proxy({ request, env }) {
  const upstream = buildUpstreamRequest(request, env);
  if (!upstream) return new Response("Not found", { status: 404 });
  try {
    // For a WebSocket upgrade the Upgrade headers travel with the request and the 101
    // response (with its socket) is returned unchanged.
    return await fetch(upstream);
  } catch {
    return new Response(JSON.stringify({ error: { code: "upstream_unavailable" } }), {
      status: 502,
      headers: { "content-type": "application/json", "cache-control": "no-store" },
    });
  }
}
