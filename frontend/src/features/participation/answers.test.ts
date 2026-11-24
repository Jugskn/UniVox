import { describe, expect, it } from "vitest";

import { questions } from "@/test/fixtures";
import {
  initialAnswers,
  serverAnswerErrors,
  toSubmission,
  validateAll,
  validateAnswer,
  type Answers,
} from "./answers";

const [single, multi, rating, short, long] = questions as [
  (typeof questions)[0],
  (typeof questions)[0],
  (typeof questions)[0],
  (typeof questions)[0],
  (typeof questions)[0],
];

describe("answer validation (mirrors the server)", () => {
  it("requires required questions of every type", () => {
    const blank = initialAnswers(questions);
    const errors = validateAll(questions, blank);
    expect(Object.keys(errors).sort()).toEqual(["q1", "q3", "q4"]);
    expect(errors.q1).toEqual(["This question is required."]);
  });

  it("single choice: exactly one option", () => {
    expect(validateAnswer(single, { kind: "choice", selected: ["o1"] })).toEqual([]);
    expect(validateAnswer(single, { kind: "choice", selected: ["o1", "o2"] })).toEqual([
      "Select one option.",
    ]);
  });

  it("multiple choice: optional, but selections must respect min and max", () => {
    expect(validateAnswer(multi, { kind: "choice", selected: [] })).toEqual([]);
    expect(validateAnswer(multi, { kind: "choice", selected: ["o3", "o4"] })).toEqual([]);
    expect(validateAnswer(multi, { kind: "choice", selected: ["o3", "o4", "o5"] })).toEqual([
      "Select between 1 and 2 options.",
    ]);
  });

  it("rating: whole numbers on the 1–5 scale", () => {
    expect(validateAnswer(rating, { kind: "rating", value: 5 })).toEqual([]);
    expect(validateAnswer(rating, { kind: "rating", value: 6 })).toHaveLength(1);
    expect(validateAnswer(rating, { kind: "rating", value: 2.5 })).toHaveLength(1);
  });

  it("text: trims, enforces max length and refuses control characters", () => {
    expect(validateAnswer(short, { kind: "text", value: "   " })).toEqual(["This question is required."]);
    expect(validateAnswer(short, { kind: "text", value: "  ok  " })).toEqual([]);
    expect(validateAnswer(short, { kind: "text", value: "x".repeat(11) })[0]).toMatch(/10 characters/);
    expect(validateAnswer(long, { kind: "text", value: "bad\u0007bell" })[0]).toMatch(/control/);
    expect(validateAnswer(long, { kind: "text", value: "line one\nline two" })).toEqual([]);
  });
});

describe("submission body", () => {
  it("includes answered questions only, trimmed, in the API shape", () => {
    const answers: Answers = {
      q1: { kind: "choice", selected: ["o2"] },
      q2: { kind: "choice", selected: [] },
      q3: { kind: "rating", value: 4 },
      q4: { kind: "text", value: "  Hopeful " },
      q5: { kind: "text", value: "" },
    };
    expect(toSubmission(questions, answers)).toEqual([
      { question: "q1", selected_options: ["o2"] },
      { question: "q3", rating: 4 },
      { question: "q4", text: "Hopeful" },
    ]);
  });

  it("prefills a revision from the current response, dropping unknown options", () => {
    const a = initialAnswers(questions, [
      { question: "q1", selected_options: ["o1"] },
      { question: "q2", selected_options: ["o3", "gone"] },
      { question: "q3", rating: 2 },
      { question: "q4", text: "Fine" },
    ]);
    expect(a.q1).toEqual({ kind: "choice", selected: ["o1"] });
    expect(a.q2).toEqual({ kind: "choice", selected: ["o3"] });
    expect(a.q3).toEqual({ kind: "rating", value: 2 });
    expect(a.q4).toEqual({ kind: "text", value: "Fine" });
    expect(a.q5).toEqual({ kind: "text", value: "" });
  });

  it("maps server field errors to questions", () => {
    const { perQuestion, general } = serverAnswerErrors({
      answers: { q2: [{ code: "selection_count", message: "Select between 1 and 2 options." }] },
      non_field_errors: [{ code: "unknown_field", message: "Unexpected field." }],
    });
    expect(perQuestion).toEqual({ q2: ["Select between 1 and 2 options."] });
    expect(general).toEqual(["Unexpected field."]);
  });
});
