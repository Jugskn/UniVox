import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { createMemoryRouter, Outlet, RouterProvider, type RouteObject } from "react-router";
import { vi } from "vitest";

import { AuthProvider } from "@/auth/AuthProvider";

export function testQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } },
  });
}

/** Renders `element` at `path` inside the real providers, with extra routes if given. */
export function renderApp(
  element: ReactElement,
  { path = "/", route = "/", routes = [] as RouteObject[], client = testQueryClient() } = {},
) {
  const router = createMemoryRouter(
    [
      {
        element: (
          <AuthProvider>
            <RouterOutletShim />
          </AuthProvider>
        ),
        children: [{ path: route, element }, ...routes, { path: "*", element: <p>other page</p> }],
      },
    ],
    { initialEntries: [path] },
  );
  const utils = render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...utils, router, client };
}

function RouterOutletShim() {
  return <Outlet />;
}

type Handler = (req: {
  url: URL;
  method: string;
  body: unknown;
  headers: Headers;
}) => { status?: number; body?: unknown } | undefined;

/** Minimal fetch mock: first matching handler wins; unmatched requests fail the test loudly. */
export function mockFetch(handlers: Record<string, Handler | { status?: number; body?: unknown }>) {
  const calls: { method: string; path: string; body: unknown; headers: Headers }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
    const method = (init.method ?? "GET").toUpperCase();
    const headers = new Headers(init.headers);
    let body: unknown = undefined;
    if (typeof init.body === "string") body = JSON.parse(init.body);
    calls.push({ method, path: url.pathname, body, headers });
    const key = Object.keys(handlers).find((k) => {
      const [m, p] = k.includes(" ") ? k.split(" ") : ["GET", k];
      return (
        m === method && (p!.endsWith("*") ? url.pathname.startsWith(p!.slice(0, -1)) : url.pathname === p)
      );
    });
    if (!key) throw new Error(`Unmocked ${method} ${url.pathname}`);
    const h = handlers[key]!;
    const res = typeof h === "function" ? (h({ url, method, body, headers }) ?? {}) : h;
    const status = res.status ?? 200;
    return new Response(res.body === undefined ? null : JSON.stringify(res.body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fn);
  return { fn, calls };
}

export function apiError(
  status: number,
  code: string,
  message = "Refused.",
  details: Record<string, unknown> = {},
) {
  return { status, body: { error: { code, message, details } } };
}
