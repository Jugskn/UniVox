import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LoginPage } from "@/features/account/LoginPage";
import { admin, participant } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { useAuth } from "./AuthProvider";
import { RequireAuth } from "./guards";

function Who() {
  const { me, logout } = useAuth();
  return (
    <div>
      <p>{me ? `signed in as ${me.email}` : "visitor"}</p>
      <button type="button" onClick={() => void logout()}>
        sign out
      </button>
    </div>
  );
}

describe("authentication", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  it("restores the session from /auth/me", async () => {
    mockFetch({ "GET /api/v1/auth/me": { body: participant } });
    renderApp(<Who />);
    expect(await screen.findByText("signed in as ana@cmu.edu.ph")).toBeInTheDocument();
  });

  it("shows one generic message for bad credentials and clears the password", async () => {
    mockFetch({
      "GET /api/v1/auth/me": apiError(401, "not_authenticated"),
      "POST /api/v1/auth/login": apiError(401, "invalid_credentials"),
    });
    renderApp(<LoginPage />, { route: "/login", path: "/login" });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/University email/), "ana@cmu.edu.ph");
    await user.type(screen.getByLabelText(/Password/), "wrong-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("don't match a verified account");
    expect(screen.getByLabelText(/Password/)).toHaveValue("");
  });

  it("signs in, refreshes the rotated CSRF token and follows a safe next path", async () => {
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": apiError(401, "not_authenticated"),
      "POST /api/v1/auth/login": { body: participant },
      "GET /api/v1/auth/csrf": { body: { csrf_token: "new" } },
    });
    const { router } = renderApp(<LoginPage />, { route: "/login", path: "/login?next=%2Fmy-responses" });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/University email/), "ana@cmu.edu.ph");
    await user.type(screen.getByLabelText(/Password/), "correct-horse-battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/my-responses"));
    expect(calls.some((c) => c.path === "/api/v1/auth/csrf")).toBe(true);
  });

  it("lets an independent administrator sign in with a non-institutional email and lands on /admin", async () => {
    const independent = { ...admin, email: "univox.platform@gmail.com" };
    mockFetch({
      "GET /api/v1/auth/me": apiError(401, "not_authenticated"),
      "POST /api/v1/auth/login": { body: independent },
      "GET /api/v1/auth/csrf": { body: { csrf_token: "new" } },
    });
    const { router } = renderApp(<LoginPage />, { route: "/login", path: "/login" });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/University email/), "univox.platform@gmail.com");
    await user.type(screen.getByLabelText(/Password/), "correct-horse-battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/admin"));
  });

  it("redirects visitors from protected routes to login with the return path", async () => {
    mockFetch({ "GET /api/v1/auth/me": apiError(401, "not_authenticated") });
    const { router } = renderApp(
      <RequireAuth>
        <p>secret</p>
      </RequireAuth>,
      {
        route: "/my-responses",
        path: "/my-responses",
        routes: [{ path: "/login", element: <p>login page</p> }],
      },
    );
    expect(await screen.findByText("login page")).toBeInTheDocument();
    expect(router.state.location.search).toBe("?next=%2Fmy-responses");
    expect(screen.queryByText("secret")).toBeNull();
  });

  it("keeps participants out of creator and admin areas", async () => {
    mockFetch({ "GET /api/v1/auth/me": { body: participant } });
    renderApp(
      <RequireAuth need="admin">
        <p>admin console</p>
      </RequireAuth>,
      { route: "/admin", path: "/admin", routes: [{ path: "/forbidden", element: <p>forbidden page</p> }] },
    );
    expect(await screen.findByText("forbidden page")).toBeInTheDocument();
  });

  it("logout drops every cached server response", async () => {
    let signedIn = true;
    mockFetch({
      "GET /api/v1/auth/me": () => (signedIn ? { body: participant } : apiError(401, "not_authenticated")),
      "POST /api/v1/auth/logout": () => {
        signedIn = false;
        return { status: 204 };
      },
      "GET /api/v1/auth/csrf": { body: {} },
    });
    const { client } = renderApp(<Who />);
    await screen.findByText(/signed in as/);
    client.setQueryData(["survey", "u-1", "s-1"], { secret: true });
    client.setQueryData(["participation", "u-1", "s-1"], { status: "SUBMITTED" });
    await userEvent.click(screen.getByRole("button", { name: "sign out" }));
    expect(await screen.findByText("visitor")).toBeInTheDocument();
    expect(client.getQueryData(["survey", "u-1", "s-1"])).toBeUndefined();
    expect(client.getQueryData(["participation", "u-1", "s-1"])).toBeUndefined();
  });

  it("a 401 from any request ends the local session and clears protected data", async () => {
    const fetch = mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/surveys/s-1/participation/": apiError(401, "not_authenticated"),
    });
    const { client } = renderApp(<Who />);
    await screen.findByText(/signed in as/);
    client.setQueryData(["participation", "u-1", "s-1"], { status: "SUBMITTED" });
    const { api } = await import("@/api/client");
    await api("/surveys/s-1/participation/").catch(() => undefined);
    expect(await screen.findByText("visitor")).toBeInTheDocument();
    expect(client.getQueryData(["participation", "u-1", "s-1"])).toBeUndefined();
    expect(fetch.fn).toHaveBeenCalled();
  });
});
