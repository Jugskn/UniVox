import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CreatorQuestion, CreatorSurvey } from "@/api/types";
import { creator } from "@/test/fixtures";
import { mockFetch, renderApp } from "@/test/utils";
import { SurveyBuilderPage } from "./SurveyBuilderPage";

function draft(overrides: Partial<CreatorSurvey> = {}): CreatorSurvey {
  return {
    id: "s-9",
    organization: "org-1",
    organization_detail: { id: "org-1", name: "Demo Society", acronym: "DS" },
    title: "Shuttle on Saturdays?",
    description: "",
    language: "en",
    starts_at: null,
    ends_at: null,
    open_to_students: true,
    open_to_faculty: false,
    eligible_colleges: [],
    eligible_year_levels: [],
    discoverability: "PUBLIC",
    results_timing: "LIVE",
    results_audience: "EVERYONE",
    allow_response_revision: false,
    text_response_visibility: "PRIVATE",
    cover_alt_text: "",
    status: "DRAFT",
    effective_status: "DRAFT",
    published_at: null,
    activated_at: null,
    closed_at: null,
    close_kind: "",
    removal: null,
    cover: null,
    question_count: 1,
    eligibility: {
      member_types: ["STUDENT"],
      colleges: [],
      year_levels: [],
      label: "Students of every college",
    },
    results: { timing: "LIVE", audience: "EVERYONE", text_responses: "PRIVATE" },
    editable_fields: [
      "title",
      "description",
      "language",
      "starts_at",
      "ends_at",
      "open_to_students",
      "open_to_faculty",
      "eligible_colleges",
      "eligible_year_levels",
      "discoverability",
      "results_timing",
      "results_audience",
      "allow_response_revision",
      "text_response_visibility",
      "cover_alt_text",
    ],
    created_at: "2026-11-24T00:00:00Z",
    updated_at: "2026-11-24T00:00:00Z",
    ...overrides,
  } as unknown as CreatorSurvey;
}

const question = {
  id: "q1",
  position: 1,
  prompt: "Would you ride on Saturdays?",
  help_text: "",
  question_type: "SINGLE_CHOICE",
  is_required: true,
  min_selections: null,
  max_selections: null,
  text_max_length: null,
  options: [
    { id: "o1", label: "Yes" },
    { id: "o2", label: "No" },
  ],
  config: {},
  updated_at: "",
} as unknown as CreatorQuestion;

describe("SurveyBuilderPage", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  function setup(
    survey: CreatorSurvey,
    readiness = { ready: true, issues: [], warnings: [] },
    extra: Parameters<typeof mockFetch>[0] = {},
  ) {
    const fetch = mockFetch({
      "GET /api/v1/auth/me": { body: creator },
      "GET /api/v1/creator/surveys/s-9/": { body: survey },
      "GET /api/v1/creator/surveys/s-9/questions/": { body: [question] },
      "GET /api/v1/creator/surveys/s-9/readiness/": { body: readiness },
      "GET /api/v1/creator/colleges/": { body: [{ code: "CAS", name: "Arts and Sciences" }] },
      ...extra,
    });
    renderApp(<SurveyBuilderPage />, { route: "/creator/surveys/:id", path: "/creator/surveys/s-9" });
    return fetch;
  }

  it("lists blocking issues and disables publishing until they are fixed", async () => {
    setup(draft(), {
      ready: false,
      issues: [{ code: "too_few_options", message: "Question 1 needs at least two options." }],
      warnings: [{ code: "no_end_time", message: "No end time set." }],
    } as never);
    expect(await screen.findByText("Question 1 needs at least two options.")).toBeInTheDocument();
    expect(screen.getByText("No end time set.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Publish" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Publish now" })).toBeDisabled();
  });

  it("publishes a ready draft after confirmation", async () => {
    const { calls } = setup(draft(), undefined, {
      "POST /api/v1/creator/surveys/s-9/publish/": {
        body: draft({
          status: "ACTIVE",
          effective_status: "ACTIVE",
          editable_fields: ["description", "cover_alt_text", "ends_at"],
        } as never),
      },
    });
    await screen.findByText("Would you ride on Saturdays?");
    await userEvent.click(screen.getByRole("button", { name: "Publish" }));
    await userEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Publish now" }),
    );
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/publish/"))).toBe(true),
    );
  });

  it("offers keyboard reordering that sends every question id once", async () => {
    const second = { ...question, id: "q2", position: 2, prompt: "Why?" } as CreatorQuestion;
    const { calls } = mockFetch({
      "GET /api/v1/auth/me": { body: creator },
      "GET /api/v1/creator/surveys/s-9/": { body: draft() },
      "GET /api/v1/creator/surveys/s-9/questions/": { body: [question, second] },
      "GET /api/v1/creator/surveys/s-9/readiness/": { body: { ready: true, issues: [], warnings: [] } },
      "POST /api/v1/creator/surveys/s-9/questions/reorder/": { body: {} },
    });
    renderApp(<SurveyBuilderPage />, { route: "/creator/surveys/:id", path: "/creator/surveys/s-9" });
    await userEvent.click(await screen.findByRole("button", { name: "Move question 2 up" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith("/reorder/"))?.body).toEqual({ question_ids: ["q2", "q1"] }),
    );
  });

  it("locks questions and substantive settings once published", async () => {
    setup(
      draft({
        status: "ACTIVE",
        effective_status: "ACTIVE",
        editable_fields: ["description", "cover_alt_text", "ends_at"],
      } as never),
    );
    expect(await screen.findByText(/Questions are locked/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add question" })).toBeNull();
    expect(screen.getByRole("button", { name: "Close survey" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Settings and audience" }));
    expect(screen.getByLabelText(/^Title/)).toBeDisabled();
    expect(screen.getByLabelText(/^Description/)).toBeEnabled();
    expect(screen.getByRole("radio", { name: /Live results/ })).toBeDisabled();
  });
});
