/** D-050: one pending-or-approved accreditation request per account; withdrawal with confirmation. */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { participant } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { AccreditationRequests } from "./AccountPage";

function request(status: string, overrides: Record<string, unknown> = {}) {
  return {
    id: `r-${status}`,
    proposed_name: `${status} Society`,
    proposed_acronym: "",
    description: "",
    reference_number: `REF-${status}`,
    organization: null,
    status,
    submitted_at: "2026-11-20T00:00:00Z",
    reviewed_at: status === "APPROVED" || status === "REJECTED" ? "2026-11-21T00:00:00Z" : null,
    decision_reason: status === "REJECTED" ? "Reference not on file" : "",
    withdrawn_at: status === "WITHDRAWN" ? "2026-11-21T00:00:00Z" : null,
    ...overrides,
  };
}
const page = (...results: unknown[]) => ({ count: results.length, next: null, previous: null, results });

describe("accreditation requests panel", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  it("offers a first request when there is none", async () => {
    mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/accreditation-requests/": { body: page() },
    });
    renderApp(<AccreditationRequests />);
    expect(await screen.findByRole("button", { name: "Request accreditation" })).toBeEnabled();
    expect(screen.getByText("You have not made any requests.")).toBeInTheDocument();
  });

  it("shows a pending request with no new-request form, and withdraws it after confirmation", async () => {
    let current = request("PENDING");
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/accreditation-requests/": () => ({ body: page(current) }),
      "POST /api/v1/accreditation-requests/r-PENDING/withdraw/": () => {
        current = request("PENDING", { status: "WITHDRAWN", withdrawn_at: "2026-11-22T00:00:00Z" });
        return { body: current };
      },
    });
    renderApp(<AccreditationRequests />);
    const panel = await screen.findByRole("group", { name: "Current request" });
    expect(within(panel).getByText("Pending review")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Request accreditation|new request/ }),
    ).not.toBeInTheDocument();

    fireEvent.click(within(panel).getByRole("button", { name: "Withdraw request" }));
    const dialog = await screen.findByRole("dialog", { name: "Withdraw this accreditation request?" });
    expect(calls.some((c) => c.method === "POST")).toBe(false); // nothing until confirmed
    fireEvent.click(within(dialog).getByRole("button", { name: "Withdraw request" }));

    expect(await screen.findByRole("button", { name: "Submit a new request" })).toBeInTheDocument();
    expect(screen.getByText("Withdrawn")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("explains that an approved request blocks another one", async () => {
    mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/accreditation-requests/": { body: page(request("APPROVED"), request("REJECTED")) },
    });
    renderApp(<AccreditationRequests />);
    expect(await screen.findByText(/another request is not\s+permitted/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /request/i })).not.toBeInTheDocument();
    expect(screen.getByText("Earlier requests")).toBeInTheDocument();
  });

  it("lets a rejected requester try again and shows the review note", async () => {
    mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/accreditation-requests/": { body: page(request("REJECTED")) },
    });
    renderApp(<AccreditationRequests />);
    expect(await screen.findByRole("button", { name: "Submit a new request" })).toBeEnabled();
    expect(screen.getByText(/Reference not on file/)).toBeInTheDocument();
  });

  it("shows the API's refusal when another device already submitted", async () => {
    let listed = page();
    mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/accreditation-requests/": () => ({ body: listed }),
      "POST /api/v1/accreditation-requests/": () => {
        listed = page(request("PENDING"));
        return apiError(
          409,
          "accreditation_request_exists",
          "You already have a pending accreditation request.",
        );
      },
    });
    renderApp(<AccreditationRequests />);
    fireEvent.click(await screen.findByRole("button", { name: "Request accreditation" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/Organization name/), { target: { value: "Chess Club" } });
    fireEvent.change(within(dialog).getByLabelText(/reference number/), { target: { value: "ACC-1" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Submit request" }));
    expect(
      await within(dialog).findByText("You already have a pending accreditation request."),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("group", { name: "Current request" })).toBeInTheDocument());
  });
});
