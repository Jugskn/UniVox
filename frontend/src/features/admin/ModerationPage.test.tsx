import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { admin } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { ModerationPage } from "./ModerationPage";

const item = {
  id: "m-1",
  survey: "s-1",
  survey_title: "Moderated comments",
  question: "q5",
  question_prompt: "Anything else?",
  status: "PENDING",
  flags: ["email"],
  text: "Contact me at ana@cmu.edu.ph about it",
  findings: [{ code: "email", severity: "direct", start: 14, end: 28 }],
  public_text: "",
  rejection_reason: "",
  created_on: "2026-11-24",
  decided_at: null,
};

describe("ModerationPage (D-037)", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  function setup(approve: Parameters<typeof mockFetch>[0][string]) {
    const fetch = mockFetch({
      "GET /api/v1/auth/me": { body: admin },
      "GET /api/v1/admin/text-moderation/": {
        body: { count: 1, next: null, previous: null, results: [item] },
      },
      "POST /api/v1/admin/text-moderation/m-1/approve/": approve,
      "POST /api/v1/admin/text-moderation/m-1/reject/": { body: { ...item, status: "REJECTED" } },
    });
    renderApp(<ModerationPage />);
    return fetch;
  }

  it("requires the de-identification confirmation before approving", async () => {
    const { calls } = setup({ body: { ...item, status: "APPROVED" } });
    await userEvent.click(await screen.findByRole("button", { name: "Review" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("ana@cmu.edu.ph").tagName).toBe("MARK");
    const approve = within(dialog).getByRole("button", { name: "Approve public copy" });
    expect(approve).toBeDisabled();
    const box = within(dialog).getByLabelText(/^Public version/);
    await userEvent.clear(box);
    await userEvent.type(box, "Contact the office about it");
    await userEvent.click(within(dialog).getByLabelText(/public version is de-identified/));
    await userEvent.click(within(dialog).getByLabelText(/reviewed the flagged details/));
    await userEvent.click(approve);
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith("/approve/"))?.body).toEqual({
        public_text: "Contact the office about it",
        confirm_deidentified: true,
        acknowledge_findings: true,
      }),
    );
  });

  it("explains a refusal when an identifier remains", async () => {
    setup(apiError(400, "identifier_remains", "An identifier remains."));
    await userEvent.click(await screen.findByRole("button", { name: "Review" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByLabelText(/public version is de-identified/));
    await userEvent.click(within(dialog).getByRole("button", { name: "Approve public copy" }));
    expect(await within(dialog).findByText(/still contains a direct identifier/)).toBeInTheDocument();
  });

  it("rejects with a reason", async () => {
    const { calls } = setup({ body: {} });
    await userEvent.click(await screen.findByRole("button", { name: "Review" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Reject instead" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith("/reject/"))?.body).toEqual({
        reason: "CONTAINS_IDENTIFIERS",
      }),
    );
  });
});
