import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { participant, surveyDetail } from "@/test/fixtures";
import { apiError, mockFetch, renderApp } from "@/test/utils";
import { QuestionnairePage } from "./QuestionnairePage";

async function answerAll(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByLabelText("Walk"));
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.click(screen.getByRole("button", { name: /Next/ })); // optional multi-choice skipped
  await user.click(screen.getByLabelText("4"));
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.type(screen.getByLabelText("Your answer"), "Hopeful");
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.click(screen.getByRole("button", { name: "Review" }));
}

describe("QuestionnairePage", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=t; path=/";
  });
  afterEach(() => vi.unstubAllGlobals());

  function setup(submit: Parameters<typeof mockFetch>[0][string]) {
    const fetch = mockFetch({
      "GET /api/v1/auth/me": { body: participant },
      "GET /api/v1/surveys/s-1/": { body: surveyDetail() },
      "POST /api/v1/surveys/s-1/response/": submit,
      "GET /api/v1/surveys/*": { status: 404, body: { error: { code: "not_found", message: "x" } } },
    });
    const app = renderApp(<QuestionnairePage mode="answer" />, {
      path: "/surveys/s-1/answer",
      route: "/surveys/:id/answer",
    });
    return { ...fetch, ...app };
  }

  it("blocks Next on a missing required answer with an accessible error", async () => {
    setup({ status: 201, body: {} });
    const user = userEvent.setup();
    await screen.findByText("How do you get to campus?");
    await user.click(screen.getByRole("button", { name: /Next/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("This question is required.");
  });

  it("submits the whole questionnaire once with an Idempotency-Key", async () => {
    const { calls, router } = setup({ status: 201, body: { survey: "s-1", status: "SUBMITTED" } });
    const user = userEvent.setup();
    await answerAll(user);
    expect(screen.getByText("Review your answers")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit answers" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/surveys/s-1"));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.headers.get("Idempotency-Key")).toMatch(/^[A-Za-z0-9_-]{8,128}$/);
    expect(post.body).toEqual({
      answers: [
        { question: "q1", selected_options: ["o1"] },
        { question: "q3", rating: 4 },
        { question: "q4", text: "Hopeful" },
      ],
    });
  });

  it("explains a duplicate submission (409 already_submitted)", async () => {
    setup(apiError(409, "already_submitted"));
    const user = userEvent.setup();
    await answerAll(user);
    await user.click(screen.getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByText(/already answered this survey/)).toBeInTheDocument();
  });

  it("maps server validation errors back to the question", async () => {
    setup(
      apiError(400, "validation_error", "Some answers are missing or invalid.", {
        answers: { q4: [{ code: "too_long", message: "Too long." }] },
      }),
    );
    const user = userEvent.setup();
    await answerAll(user);
    await user.click(screen.getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByText("One word.")).toBeInTheDocument();
    expect(
      screen
        .getAllByRole("alert")
        .map((a) => a.textContent)
        .join(" "),
    ).toContain("Too long.");
  });

  it("reuses the same Idempotency-Key when retrying after a network failure", async () => {
    let attempt = 0;
    const keys: string[] = [];
    const { calls } = setup((req) => {
      keys.push(req.headers.get("Idempotency-Key") ?? "");
      attempt++;
      if (attempt === 1) throw new TypeError("offline");
      return { status: 201, body: {} };
    });
    const user = userEvent.setup();
    await answerAll(user);
    await user.click(screen.getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByText(/retrying is safe/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit answers" }));
    await waitFor(() => expect(keys).toHaveLength(2));
    expect(keys[0]).toBe(keys[1]);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(2);
  });
});
