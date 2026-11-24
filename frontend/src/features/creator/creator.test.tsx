import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HighlightedText } from "@/features/admin/ModerationPage";
import { toQuestionPayload } from "./QuestionsEditor";
import { fromLocalInput, toLocalInput } from "./SettingsForm";

describe("survey builder payloads", () => {
  it("sends choice options as one ordered list, keeping ids and dropping blanks", () => {
    const body = toQuestionPayload({
      prompt: "  Best day? ",
      help_text: "",
      question_type: "MULTIPLE_CHOICE",
      is_required: false,
      min_selections: "1",
      max_selections: "2",
      text_max_length: "",
      options: [
        { id: "o1", label: "Monday", key: "a" },
        { label: "  ", key: "b" },
        { label: "Friday ", key: "c" },
      ],
    });
    expect(body).toEqual({
      prompt: "Best day?",
      help_text: "",
      question_type: "MULTIPLE_CHOICE",
      is_required: false,
      options: [{ id: "o1", label: "Monday" }, { label: "Friday" }],
      min_selections: 1,
      max_selections: 2,
    });
  });

  it("sends only the settings that apply to the type", () => {
    const rating = toQuestionPayload({
      prompt: "Rate",
      help_text: "",
      question_type: "RATING",
      is_required: true,
      min_selections: "3",
      max_selections: "",
      text_max_length: "9",
      options: [],
    });
    expect(rating).toEqual({ prompt: "Rate", help_text: "", question_type: "RATING", is_required: true });
    const text = toQuestionPayload({
      prompt: "Why",
      help_text: "",
      question_type: "SHORT_TEXT",
      is_required: true,
      min_selections: "",
      max_selections: "",
      text_max_length: "120",
      options: [],
    });
    expect(text.text_max_length).toBe(120);
  });

  it("round-trips datetime-local values through ISO", () => {
    const iso = new Date(2026, 10, 30, 9, 15).toISOString();
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso);
    expect(fromLocalInput("")).toBeNull();
    expect(toLocalInput(null)).toBe("");
  });
});

describe("moderation", () => {
  it("highlights flagged spans as text, never as HTML", () => {
    const text = "Email me at <b>x@y.z</b> please";
    const { container } = render(
      <HighlightedText text={text} findings={[{ code: "email", severity: "direct", start: 15, end: 20 }]} />,
    );
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByText("x@y.z")).toBeInTheDocument();
    expect(container.querySelector("mark")).toHaveTextContent("x@y.z");
    expect(container.textContent).toContain("<b>");
  });
});
