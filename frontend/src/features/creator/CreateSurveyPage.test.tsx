import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { GeneratedSurvey } from "@/api/types";
import { creator } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { CreateSurveyPage } from "./CreateSurveyPage";
import { toQuestionBody } from "./GenesPanel";

const generated: GeneratedSurvey = {
  title: "Library feedback",
  description: "Help improve the library.",
  language: "en",
  questions: [
    {
      prompt: "How often do you visit?",
      help_text: "",
      question_type: "SINGLE_CHOICE",
      is_required: true,
      options: ["Daily", "Weekly"],
      min_selections: null,
      max_selections: null,
      text_max_length: null,
    },
    {
      prompt: "Which services?",
      help_text: "",
      question_type: "MULTIPLE_CHOICE",
      is_required: false,
      options: ["Books", "Printing", "Rooms"],
      min_selections: 1,
      max_selections: 2,
      text_max_length: null,
    },
    {
      prompt: "Rate the space",
      help_text: "",
      question_type: "RATING",
      is_required: true,
      options: [],
      min_selections: null,
      max_selections: null,
      text_max_length: null,
    },
    {
      prompt: "Anything else?",
      help_text: "",
      question_type: "LONG_TEXT",
      is_required: false,
      options: [],
      min_selections: null,
      max_selections: null,
      text_max_length: 1000,
    },
  ],
};
const created = { id: "s-new", title: "Library feedback" };

function setup(extra: Parameters<typeof mockFetch>[0] = {}) {
  const fetch = mockFetch({
    "GET /api/v1/auth/me": { body: creator },
    "POST /api/v1/creator/surveys/": { status: 201, body: created },
    ...extra,
  });
  renderApp(<CreateSurveyPage />, {
    route: "/creator/surveys/new",
    path: "/creator/surveys/new",
    routes: [{ path: "/creator/surveys/:id", element: <p>builder page</p> }],
  });
  return fetch;
}

async function signedIn() {
  await screen.findByRole("option", { name: "Demo Society" });
}

async function openGenes() {
  await signedIn();
  await userEvent.click(await screen.findByRole("button", { name: /Generate with GENES/ }));
  await userEvent.type(
    screen.getByLabelText(/What is the survey about/),
    "Satisfaction with library study spaces",
  );
}

beforeEach(() => {
  document.cookie = "csrftoken=t; path=/";
});
afterEach(() => vi.unstubAllGlobals());

describe("toQuestionBody", () => {
  it("sends only what applies to each type", () => {
    const [single, multi, rating, long] = generated.questions.map(toQuestionBody);
    expect(single).toMatchObject({ options: [{ label: "Daily" }, { label: "Weekly" }] });
    expect(single).not.toHaveProperty("min_selections");
    expect(multi).toMatchObject({ min_selections: 1, max_selections: 2 });
    expect(rating).toEqual({
      prompt: "Rate the space",
      help_text: "",
      question_type: "RATING",
      is_required: true,
    });
    expect(long).toMatchObject({ text_max_length: 1000 });
    expect(long).not.toHaveProperty("options");
  });
});

describe("Create survey: GENES", () => {
  it("keeps manual creation as the default and fully working", async () => {
    const { calls } = setup();
    await signedIn();
    await userEvent.type(await screen.findByLabelText(/Title/), "My survey");
    await userEvent.click(screen.getByRole("button", { name: "Create draft" }));
    expect(await screen.findByText("builder page")).toBeInTheDocument();
    expect(calls.some((c) => c.path.includes("generate"))).toBe(false);
  });

  it("shows the accuracy and privacy notice", async () => {
    setup();
    await openGenes();
    expect(screen.getByText(/may be inaccurate/i)).toBeInTheDocument();
    expect(screen.getByText(/personal or confidential information/i)).toBeInTheDocument();
    expect(screen.getByText(/processed by Google Gemini or Groq/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing is saved until you choose/)).toBeInTheDocument();
    // Provider choice and failover are automatic: there is nothing to pick.
    expect(screen.queryByLabelText(/provider|model/i)).not.toBeInTheDocument();
  });

  it("shows progress while a draft is being generated", async () => {
    const { fn } = setup();
    vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes("/generate/") ? new Promise<Response>(() => undefined) : fn(input, init),
    );
    await openGenes();
    await userEvent.click(screen.getByRole("button", { name: /Generate survey/ }));
    expect(await screen.findByRole("status")).toHaveTextContent(/GENES is drafting your survey/);
    expect(screen.getByRole("button", { name: /Generating/ })).toBeDisabled();
  });

  it("explains a declined description without calling it a setup problem", async () => {
    setup({
      "POST /api/v1/creator/surveys/generate/": apiError(422, "genes_refused", "GENES declined."),
    });
    await openGenes();
    await userEvent.click(screen.getByRole("button", { name: /Generate survey/ }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("GENES declined this request");
    expect(alert).not.toHaveTextContent(/administrator needs to fix/);
    expect(screen.getByLabelText(/What is the survey about/)).toHaveValue(
      "Satisfaction with library study spaces",
    );
    expect(screen.getByRole("button", { name: "Create the survey manually" })).toBeInTheDocument();
  });

  it("previews without saving, then creates a new draft with every question on acceptance", async () => {
    const { calls } = setup({
      "POST /api/v1/creator/surveys/generate/": { body: generated },
      "POST /api/v1/creator/surveys/s-new/questions/": { status: 201, body: {} },
    });
    await openGenes();
    await userEvent.type(screen.getByLabelText(/Target audience/), "Undergraduates");
    await userEvent.click(screen.getByRole("button", { name: /Generate survey/ }));
    expect(await screen.findByText("Library feedback")).toBeInTheDocument();
    expect(screen.getByText(/How often do you visit/)).toBeInTheDocument();
    const gen = calls.find((c) => c.path.endsWith("/generate/"));
    expect(gen?.body).toMatchObject({
      organization: "org-1",
      question_count: 8,
      language: "en",
      audience: "Undergraduates",
    });
    // Preview is not persisted.
    expect(calls.filter((c) => c.method === "POST" && !c.path.endsWith("/generate/"))).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Use this draft" }));
    expect(await screen.findByText("builder page")).toBeInTheDocument();
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts.map((c) => c.path)).toEqual([
      "/api/v1/creator/surveys/generate/",
      "/api/v1/creator/surveys/",
      ...generated.questions.map(() => "/api/v1/creator/surveys/s-new/questions/"),
    ]);
    expect(posts[1]!.body).toMatchObject({ title: "Library feedback", language: "en" });
    expect(posts[1]!.body).not.toHaveProperty("open_to_students"); // no eligibility from GENES
    expect(calls.some((c) => c.path.endsWith("/publish/"))).toBe(false);
  });

  it("regenerates on request", async () => {
    const { calls } = setup({ "POST /api/v1/creator/surveys/generate/": { body: generated } });
    await openGenes();
    await userEvent.click(screen.getByRole("button", { name: /Generate survey/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Regenerate/ }));
    await waitFor(() => expect(calls.filter((c) => c.path.endsWith("/generate/"))).toHaveLength(2));
  });

  it("explains failures and leaves manual creation available", async () => {
    setup({
      "POST /api/v1/creator/surveys/generate/": apiError(
        503,
        "genes_quota_exhausted",
        "The free GENES quota is used up for now. Try again later or create manually.",
      ),
    });
    await openGenes();
    await userEvent.click(screen.getByRole("button", { name: /Generate survey/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/quota is used up/);
    await userEvent.click(screen.getByRole("button", { name: /Start from scratch/ }));
    expect(screen.getByRole("button", { name: "Create draft" })).toBeInTheDocument();
  });

  it("removes the half-made draft if saving a question fails", async () => {
    const { calls } = setup({
      "POST /api/v1/creator/surveys/generate/": { body: generated },
      "POST /api/v1/creator/surveys/s-new/questions/": apiError(400, "validation_error", "Bad."),
      "DELETE /api/v1/creator/surveys/s-new/": { status: 204 },
    });
    await openGenes();
    await userEvent.click(screen.getByRole("button", { name: /Generate survey/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Use this draft" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE" && c.path === "/api/v1/creator/surveys/s-new/")).toBe(
      true,
    );
    expect(screen.queryByText("builder page")).not.toBeInTheDocument();
  });

  it("sends one request for repeated clicks and keeps the brief after a failure", async () => {
    const { calls } = setup({
      "POST /api/v1/creator/surveys/generate/": apiError(502, "genes_provider_error", "Having trouble."),
    });
    await openGenes();
    await userEvent.type(screen.getByLabelText(/Target audience/), "Faculty");
    await userEvent.selectOptions(screen.getByLabelText(/Survey language/), "ceb");
    const generateButton = screen.getByRole("button", { name: /Generate survey/ });
    // Two clicks in the same tick, before the first request can settle.
    fireEvent.click(generateButton);
    fireEvent.click(generateButton);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Having trouble/);
    expect(calls.filter((c) => c.path.endsWith("/generate/"))).toHaveLength(1);
    // No cooldown was announced, so no countdown is invented.
    expect(screen.queryByText(/try again in/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Generate survey/ })).toBeEnabled();

    await userEvent.click(screen.getByRole("button", { name: "Create the survey manually" }));
    expect(screen.getByRole("button", { name: "Create draft" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Generate with GENES/ }));
    expect(screen.getByLabelText(/What is the survey about/)).toHaveValue(
      "Satisfaction with library study spaces",
    );
    expect(screen.getByLabelText(/Target audience/)).toHaveValue("Faculty");
    expect(screen.getByLabelText(/Survey language/)).toHaveValue("ceb");
  });

  it("counts a server cooldown down and re-enables generation when it ends", async () => {
    setup({
      "POST /api/v1/creator/surveys/generate/": apiError(503, "genes_unavailable", "Not configured.", {
        retry_after_seconds: 2,
      }),
    });
    await openGenes();
    const button = screen.getByRole("button", { name: /Generate survey/ });
    await userEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent(/repeated attempts won.t help/);
    expect(screen.getByText("You can try again in 0:02.")).toBeInTheDocument();
    expect(button).toBeDisabled();
    expect(await screen.findByText("You can try again now.", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(button).toBeEnabled();
  });

  it("does not call GENES for an empty or too-short prompt", async () => {
    const { calls } = setup();
    await userEvent.click(await screen.findByRole("button", { name: /Generate with GENES/ }));
    expect(screen.getByRole("button", { name: /Generate survey/ })).toBeDisabled();
    expect(calls.some((c) => c.path.includes("generate"))).toBe(false);
  });
});
