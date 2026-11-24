/**
 * Questionnaire answer state, client-side validation (mirrors docs/API.md; the server
 * re-validates everything) and conversion to the submission body.
 */
import type { AnswerInput, QuestionRead } from "@/api/types";

export type AnswerValue =
  | { kind: "choice"; selected: string[] }
  | { kind: "rating"; value: number | null }
  | { kind: "text"; value: string };

export type Answers = Record<string, AnswerValue>;

// Control characters other than tab and line breaks are refused by the server.
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/;

export function selectionBounds(q: QuestionRead): { min: number; max: number } {
  const sel = (q.config as { selection?: { min?: number; max?: number } }).selection;
  if (q.question_type === "SINGLE_CHOICE") return { min: 1, max: 1 };
  return { min: sel?.min ?? 1, max: sel?.max ?? q.options.length };
}

export function ratingScale(q: QuestionRead): { min: number; max: number } {
  const scale = (q.config as { scale?: { min?: number; max?: number } }).scale;
  return { min: scale?.min ?? 1, max: scale?.max ?? 5 };
}

export function textMaxLength(q: QuestionRead): number {
  const max = (q.config as { max_length?: number }).max_length;
  return typeof max === "number" ? max : q.question_type === "SHORT_TEXT" ? 200 : 2000;
}

export function emptyAnswer(q: QuestionRead): AnswerValue {
  if (q.question_type === "RATING") return { kind: "rating", value: null };
  if (q.question_type === "SHORT_TEXT" || q.question_type === "LONG_TEXT") return { kind: "text", value: "" };
  return { kind: "choice", selected: [] };
}

export function initialAnswers(questions: QuestionRead[], existing?: AnswerInput[]): Answers {
  const byQuestion = new Map((existing ?? []).map((a) => [a.question, a]));
  const out: Answers = {};
  for (const q of questions) {
    const prior = byQuestion.get(q.id);
    const blank = emptyAnswer(q);
    if (!prior) out[q.id] = blank;
    else if (blank.kind === "choice") {
      const valid = new Set(q.options.map((o) => o.id));
      out[q.id] = { kind: "choice", selected: (prior.selected_options ?? []).filter((id) => valid.has(id)) };
    } else if (blank.kind === "rating") out[q.id] = { kind: "rating", value: prior.rating ?? null };
    else out[q.id] = { kind: "text", value: prior.text ?? "" };
  }
  return out;
}

export function isAnswered(a: AnswerValue | undefined): boolean {
  if (!a) return false;
  if (a.kind === "choice") return a.selected.length > 0;
  if (a.kind === "rating") return a.value !== null;
  return a.value.trim().length > 0;
}

/** Problems with one answer, in the server's wording style. Empty list = fine. */
export function validateAnswer(q: QuestionRead, a: AnswerValue | undefined): string[] {
  const answered = isAnswered(a);
  if (!answered) return q.is_required ? ["This question is required."] : [];
  if (!a) return [];
  if (a.kind === "choice") {
    const { min, max } = selectionBounds(q);
    const n = a.selected.length;
    if (q.question_type === "SINGLE_CHOICE" && n !== 1) return ["Select one option."];
    if (n < min || n > max)
      return [
        min === max
          ? `Select exactly ${min} option${min === 1 ? "" : "s"}.`
          : `Select between ${min} and ${max} options.`,
      ];
    return [];
  }
  if (a.kind === "rating") {
    const { min, max } = ratingScale(q);
    return a.value !== null && (a.value < min || a.value > max || !Number.isInteger(a.value))
      ? [`Choose a rating from ${min} to ${max}.`]
      : [];
  }
  const text = a.value.trim();
  const max = textMaxLength(q);
  const problems: string[] = [];
  if ([...text].length > max) problems.push(`Keep your answer to ${max} characters or fewer.`);
  if (CONTROL.test(text)) problems.push("Remove unsupported control characters.");
  return problems;
}

export function validateAll(questions: QuestionRead[], answers: Answers): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const q of questions) {
    const problems = validateAnswer(q, answers[q.id]);
    if (problems.length) out[q.id] = problems;
  }
  return out;
}

/** The submission body: answered questions only (optional blanks are left out). */
export function toSubmission(questions: QuestionRead[], answers: Answers): AnswerInput[] {
  const out: AnswerInput[] = [];
  for (const q of questions) {
    const a = answers[q.id];
    if (!a || !isAnswered(a)) continue;
    if (a.kind === "choice") out.push({ question: q.id, selected_options: a.selected });
    else if (a.kind === "rating") out.push({ question: q.id, rating: a.value });
    else out.push({ question: q.id, text: a.value.trim() });
  }
  return out;
}

/** Server field errors (`details.answers[<question id>]`) to messages per question. */
export function serverAnswerErrors(details: Record<string, unknown>): {
  perQuestion: Record<string, string[]>;
  general: string[];
} {
  const perQuestion: Record<string, string[]> = {};
  const general: string[] = [];
  const answers = details.answers;
  const msg = (v: unknown): string[] =>
    Array.isArray(v)
      ? v.map((x) =>
          typeof x === "string"
            ? x
            : typeof (x as { message?: unknown })?.message === "string"
              ? (x as { message: string }).message
              : "Invalid answer.",
        )
      : typeof v === "string"
        ? [v]
        : [];
  if (answers && typeof answers === "object" && !Array.isArray(answers)) {
    for (const [qid, v] of Object.entries(answers as Record<string, unknown>)) perQuestion[qid] = msg(v);
  } else if (answers) general.push(...msg(answers));
  if (details.non_field_errors) general.push(...msg(details.non_field_errors));
  return { perQuestion, general };
}

export function sameAnswers(a: Answers, b: Answers): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** One-line summary of an answer for the review step. */
export function summarize(q: QuestionRead, answers: Answers): string {
  const a = answers[q.id];
  if (!a || !isAnswered(a)) return q.is_required ? "Not answered (required)" : "Skipped (optional)";
  if (a.kind === "choice")
    return q.options
      .filter((o) => a.selected.includes(o.id))
      .map((o) => o.label)
      .join(", ");
  if (a.kind === "rating") return `${a.value} out of 5`;
  const t = a.value.trim();
  return t.length > 160 ? `${t.slice(0, 160)}…` : t;
}
