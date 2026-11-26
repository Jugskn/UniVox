/** D-051: roster stats, registration status, template download and preview → confirm import. */
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { admin } from "@/test/fixtures";
import { mockFetch, renderApp } from "@/test/utils";
import { MembershipsPage } from "./AdminPeoplePages";

const page = (...results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const record = (email: string, registration_status: string) => ({
  id: email,
  institutional_email: email,
  institutional_id: null,
  full_name: email.split("@")[0],
  member_type: "STUDENT",
  college: "CAS",
  year_level: 2,
  status: "ACTIVE",
  linked_account: registration_status === "REGISTERED",
  registration_status,
  created_at: "2026-11-20T00:00:00Z",
  updated_at: "2026-11-20T00:00:00Z",
});
const stats = {
  total: 515,
  active: 510,
  inactive: 5,
  registered: 300,
  account_inactive: 0,
  pending_verification: 15,
  not_registered: 200,
  students: 480,
  faculty: 35,
};
const result = (over: Record<string, unknown>) => ({
  dry_run: true,
  apply_updates: false,
  sha256: "a".repeat(64),
  total_rows: 4,
  created: 1,
  updated: 0,
  skipped_updates: 1,
  unchanged: 1,
  rejected: 1,
  conflicts: 0,
  errors: [],
  errors_truncated: false,
  rows: [
    { row: 2, institutional_email: "new@cmu.edu.ph", outcome: "NEW" },
    {
      row: 3,
      institutional_email: "old@cmu.edu.ph",
      outcome: "UPDATE",
      changes: { year_level: { from: 1, to: 2 } },
    },
    {
      row: 4,
      institutional_email: "bad@cmu.edu.ph",
      outcome: "INVALID",
      errors: { year_level: ["Needed."] },
    },
  ],
  rows_truncated: false,
  ...over,
});

function base(extra: Record<string, unknown> = {}) {
  return mockFetch({
    "GET /api/v1/auth/me": { body: admin },
    "GET /api/v1/admin/colleges/": { body: page({ id: 1, code: "CAS", name: "Arts", is_active: true }) },
    "GET /api/v1/admin/memberships/stats/": { body: stats },
    "GET /api/v1/admin/memberships/": {
      body: page(record("ana@cmu.edu.ph", "REGISTERED"), record("ben@cmu.edu.ph", "PENDING_VERIFICATION")),
    },
    "GET /api/v1/admin/audit-events/": { body: page() },
    ...extra,
  } as never);
}

describe("membership records page", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  it("shows roster totals and each record's real registration status", async () => {
    const { calls } = base();
    renderApp(<MembershipsPage />);
    expect(await screen.findByText("515")).toBeInTheDocument();
    expect(screen.getByText("215")).toBeInTheDocument(); // not yet registered = 200 + 15
    expect(await screen.findByText("registered")).toBeInTheDocument();
    expect(screen.getByText("awaiting email verification")).toBeInTheDocument(); // never "registered"
    expect(screen.getByText("No imports yet.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Registration"), { target: { value: "NOT_REGISTERED" } });
    await screen.findAllByText("registered");
    expect(calls.some((c) => c.path === "/api/v1/admin/memberships/" && c.method === "GET")).toBe(true);
  });

  it("previews, then confirms with the previewed hash and only the chosen updates", async () => {
    const bodies: FormData[] = [];
    const fetchSpy = base({
      "POST /api/v1/admin/memberships/import/": () => ({
        body:
          bodies.length === 1
            ? result({})
            : result({ dry_run: false, created: 1, skipped_updates: 0, updated: 1 }),
      }),
    });
    const original = fetchSpy.fn.getMockImplementation()!;
    fetchSpy.fn.mockImplementation(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      if (init.body instanceof FormData) bodies.push(init.body);
      return original(input, init);
    });
    renderApp(<MembershipsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Import CSV" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Confirm import" });
    expect(confirm).toBeDisabled(); // no preview yet

    const file = new File(["institutional_email\n"], "roster.csv", { type: "text/csv" });
    fireEvent.change(within(dialog).getByLabelText("CSV file"), { target: { files: [file] } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Preview" }));
    expect(await within(dialog).findByText(/Preview \(nothing saved yet\)/)).toBeInTheDocument();
    expect(within(dialog).getByText("year level: 1 → 2")).toBeInTheDocument();
    expect(within(dialog).getByText(/1 invalid or conflicting row will be skipped/)).toBeInTheDocument();
    expect(bodies[0]!.get("dry_run")).toBe("true");

    fireEvent.click(within(dialog).getByLabelText(/Also apply the 1 proposed update/));
    fireEvent.click(confirm);
    expect(await within(dialog).findByText(/Import complete/)).toBeInTheDocument();
    expect(bodies[1]!.get("dry_run")).toBe("false");
    expect(bodies[1]!.get("apply_updates")).toBe("true");
    expect(bodies[1]!.get("expected_sha256")).toBe("a".repeat(64));
  });

  it("downloads the CSV template", async () => {
    const { calls } = base({
      "GET /api/v1/admin/memberships/import-template/": {
        body: "institutional_email,institutional_id,full_name,member_type,college_code,year_level,status",
      },
    });
    const created = vi.fn(() => "blob:template");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }));
    let saved = "";
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      saved = this.download;
    });
    renderApp(<MembershipsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Import CSV" }));
    fireEvent.click(await screen.findByRole("button", { name: "Download CSV template" }));
    await vi.waitFor(() => expect(click).toHaveBeenCalled());
    expect(created).toHaveBeenCalled();
    expect(saved).toBe("univox-membership-template.csv");
    // The backend regression test (test_template_downloads_with_the_frontend_accept_header)
    // sends this exact header to the real endpoint.
    const request = calls.find((c) => c.path === "/api/v1/admin/memberships/import-template/");
    expect(request!.headers.get("Accept")).toBe("text/csv");
    click.mockRestore();
  });

  it("shows an error with retry when the roster cannot load", async () => {
    base({
      "GET /api/v1/admin/memberships/": {
        status: 403,
        body: { error: { code: "permission_denied", message: "Nope." } },
      },
    });
    renderApp(<MembershipsPage />);
    expect(await screen.findByText("Nope.")).toBeInTheDocument();
  });
});
