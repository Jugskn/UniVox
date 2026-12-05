/** Sign-up and recovery: the simplified pages keep the three-step verification workflow. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { participant } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { LoginPage } from "./LoginPage";
import { ForgotPasswordPage, RegisterPage } from "./RegisterPages";

const PASSWORD = "A-long-test-passw0rd";
const signedOut = apiError(401, "not_authenticated");

describe("authentication pages", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  it("sign-in offers password recovery and registration", async () => {
    mockFetch({ "GET /api/v1/auth/me": signedOut });
    renderApp(<LoginPage />, { route: "/login", path: "/login" });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Forgot password?" })).toHaveAttribute(
      "href",
      "/forgot-password",
    );
    expect(screen.getByRole("link", { name: "Create an account" })).toHaveAttribute("href", "/register");
  });

  it("registers through email, code and password", async () => {
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": signedOut,
      "POST /api/v1/auth/register/request-otp": { status: 202, body: {} },
      "POST /api/v1/auth/register/verify-otp": { body: { ticket: "t-1", expires_in_seconds: 600 } },
      "POST /api/v1/auth/register/complete": { status: 201, body: participant },
    });
    renderApp(<RegisterPage />, { route: "/register", path: "/register" });
    const user = userEvent.setup();
    expect(await screen.findByRole("heading", { name: "Create an account" })).toBeInTheDocument();
    expect(screen.getByText(/6-digit verification code to your @cmu\.edu\.ph/)).toBeInTheDocument();
    expect(screen.getByText("Already registered?", { exact: false })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/University email/), "someone@gmail.com");
    await user.click(screen.getByRole("button", { name: "Send verification code" }));
    expect(screen.getByText(/ending in @cmu\.edu\.ph/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/University email/));
    await user.type(screen.getByLabelText(/University email/), "ana@cmu.edu.ph");
    await user.click(screen.getByRole("button", { name: "Send verification code" }));

    await user.type(await screen.findByLabelText(/6-digit code/), "123456");
    expect(screen.getByText(/expires in 10 minutes/)).toHaveTextContent("spam or junk folder");
    await user.click(screen.getByRole("button", { name: "Verify code" }));

    expect(await screen.findByText(/never on your answers/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^New password/), PASSWORD);
    await user.type(screen.getByLabelText(/^Confirm password/), PASSWORD);
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Your account is ready")).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/api/v1/auth/register/request-otp")).toHaveLength(1);
  });

  it("recovers a password through email, code and new password", async () => {
    mockFetch({
      "GET /api/v1/auth/me": signedOut,
      "POST /api/v1/auth/password-recovery/request-otp": { status: 202, body: {} },
      "POST /api/v1/auth/password-recovery/verify-otp": { body: { ticket: "t-2", expires_in_seconds: 600 } },
      "POST /api/v1/auth/password-recovery/complete": { status: 204 },
    });
    renderApp(<ForgotPasswordPage />, { route: "/forgot-password", path: "/forgot-password" });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/University email/), "ana@cmu.edu.ph");
    await user.click(screen.getByRole("button", { name: "Send verification code" }));
    await user.type(await screen.findByLabelText(/6-digit code/), "123456");
    await user.click(screen.getByRole("button", { name: "Verify code" }));
    await user.type(await screen.findByLabelText(/^New password/), PASSWORD);
    await user.type(screen.getByLabelText(/^Confirm password/), PASSWORD);
    await user.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText("Password changed")).toBeInTheDocument();
  });
});
