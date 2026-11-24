import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { participant, released, surveyDetail } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { SurveyDetailPage } from "./SurveyDetailPage";

class NoSocket {
  onopen = null;
  onclose = null;
  onmessage = null;
  onerror = null;
  readyState = 0;
  close() {}
  send() {}
}

describe("SurveyDetailPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  function render(me: unknown, participation?: unknown, detail = surveyDetail()) {
    vi.stubGlobal("WebSocket", NoSocket);
    mockFetch({
      "GET /api/v1/auth/me": me ? { body: me } : apiError(401, "not_authenticated"),
      "GET /api/v1/surveys/s-1/": { body: detail },
      "GET /api/v1/surveys/s-1/participation/": { body: participation },
      "GET /api/v1/surveys/s-1/results/": { body: released(6) },
    });
    renderApp(<SurveyDetailPage />, { route: "/surveys/:id", path: "/surveys/s-1" });
  }

  it("asks visitors to sign in and still shows public results", async () => {
    render(
      null,
      undefined,
      surveyDetail({
        viewer_eligibility: {
          status: "AUTHENTICATION_REQUIRED",
          reasons: [],
          can_participate: false,
          accepting_responses: true,
          state_reason: null,
        },
      }),
    );
    expect(await screen.findByRole("link", { name: "Sign in to answer" })).toHaveAttribute(
      "href",
      "/login?next=%2Fsurveys%2Fs-1",
    );
    expect(await screen.findByTestId("respondent-count")).toHaveTextContent("6");
  });

  it("offers answering to an eligible member", async () => {
    render(participant, {
      survey: "s-1",
      status: "NOT_PARTICIPATED",
      submitted_at: null,
      revised_at: null,
      revision_count: 0,
      can_submit: true,
      can_revise: false,
      can_withdraw: false,
      allow_response_revision: true,
      eligibility: {},
    });
    expect(await screen.findByRole("link", { name: "Answer survey" })).toHaveAttribute(
      "href",
      "/surveys/s-1/answer",
    );
  });

  it("offers revision and withdrawal after submitting", async () => {
    render(participant, {
      survey: "s-1",
      status: "SUBMITTED",
      submitted_at: "2026-11-24T01:00:00Z",
      revised_at: null,
      revision_count: 1,
      can_submit: false,
      can_revise: true,
      can_withdraw: true,
      allow_response_revision: true,
      eligibility: {},
    });
    expect(await screen.findByRole("link", { name: "Review and revise answers" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Withdraw my response" })).toBeInTheDocument();
    expect(screen.getByText(/revised 1 time/)).toBeInTheDocument();
  });

  it("explains ineligibility with the backend's reasons", async () => {
    render(
      participant,
      {
        survey: "s-1",
        status: "NOT_PARTICIPATED",
        submitted_at: null,
        revised_at: null,
        revision_count: 0,
        can_submit: false,
        can_revise: false,
        can_withdraw: false,
        allow_response_revision: true,
        eligibility: {},
      },
      surveyDetail({
        viewer_eligibility: {
          status: "INELIGIBLE",
          reasons: [{ code: "college", message: "Only for the College of Engineering." }],
          can_participate: false,
          accepting_responses: true,
          state_reason: null,
        },
      }),
    );
    expect(await screen.findByText("Not eligible")).toBeInTheDocument();
    expect(screen.getByText("Only for the College of Engineering.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Answer survey" })).toBeNull();
  });
});
