import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { questions } from "@/test/fixtures";
import { PreviewQuestionnaire } from "./PreviewQuestionnaire";

describe("PreviewQuestionnaire", () => {
  const fetchSpy = vi.fn();
  beforeEach(() => {
    fetchSpy.mockReset();
    vi.stubGlobal("fetch", fetchSpy);
    vi.spyOn(Storage.prototype, "setItem");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("walks through all five question types, validates, reviews and finishes without any request", async () => {
    const user = userEvent.setup();
    render(<PreviewQuestionnaire questions={questions} />);

    expect(screen.getByText(/Preview mode/)).toBeInTheDocument();
    expect(screen.getAllByText("PREVIEW").length).toBeGreaterThan(0);

    // Q1 is required: Next is refused until it is answered.
    await user.click(screen.getByRole("button", { name: /Next/ }));
    expect(screen.getByText("How do you get to campus?")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    await user.click(screen.getByLabelText("Walk"));
    await user.click(screen.getByRole("button", { name: /Next/ }));

    // Q2 multiple choice (optional): skip.
    expect(screen.getByText("Which services?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Next/ }));

    // Q3 rating, Q4 short text, Q5 long text: advance, answering where required.
    for (let i = 3; i <= 5; i++) {
      const q = questions[i - 1]!;
      expect(screen.getByText(q.prompt)).toBeInTheDocument();
      if (q.question_type === "SHORT_TEXT" || q.question_type === "LONG_TEXT") {
        await user.type(screen.getByRole("textbox"), "hello");
      } else if (q.question_type === "RATING") {
        await user.click(screen.getAllByRole("radio")[3]!);
      }
      await user.click(screen.getByRole("button", { name: i === 5 ? /Review/ : /Next/ }));
    }

    expect(screen.getByRole("heading", { name: "Review your answers" })).toBeInTheDocument();
    expect(screen.getByText("Walk")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Finish preview" }));
    expect(screen.getByRole("heading", { name: "Preview complete" })).toBeInTheDocument();
    expect(screen.getByText(/nothing was submitted/)).toBeInTheDocument();

    // Restarting clears the answers.
    await user.click(screen.getByRole("button", { name: /Start the preview again/ }));
    expect(screen.getByLabelText("Walk")).not.toBeChecked();

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(Storage.prototype.setItem).not.toHaveBeenCalled();
  });

  it("an unanswered required question blocks finishing and sends the creator back to it", async () => {
    const user = userEvent.setup();
    render(<PreviewQuestionnaire questions={questions} />);
    await user.click(screen.getByRole("button", { name: "Preview question 5" }));
    await user.click(screen.getByRole("button", { name: /Review/ }));
    await user.click(screen.getByRole("button", { name: "Finish preview" }));
    expect(screen.getByText("How do you get to campus?")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Preview complete" })).not.toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
