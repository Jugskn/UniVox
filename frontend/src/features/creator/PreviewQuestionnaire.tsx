/**
 * Interactive participant preview for creators. It reuses the participant's field component
 * and validation (`QuestionField`, `answers.ts`) so what the creator tries is what
 * participants get: one question at a time, required/optional rules, a review step.
 *
 * Nothing leaves the browser. There is no submit call, no idempotency key, no participation
 * record and no storage: answers live in this component's state and vanish when it closes.
 * The only request is the read-only preview GET made by the dialog that hosts this.
 */
import { ArrowLeft, ArrowRight, CheckCircle2, Eye, RotateCcw } from "lucide-react";
import { useRef, useState } from "react";

import type { QuestionRead } from "@/api/types";
import { Button } from "@/components/ui/Button";
import {
  initialAnswers,
  isAnswered,
  summarize,
  validateAll,
  validateAnswer,
  type Answers,
} from "@/features/participation/answers";
import { QuestionField } from "@/features/participation/QuestionField";
import { cn } from "@/lib/format";

export function PreviewQuestionnaire({ questions }: { questions: QuestionRead[] }) {
  const sorted = [...questions].sort((a, b) => a.position - b.position);
  const [answers, setAnswers] = useState<Answers>(() => initialAnswers(sorted));
  const [step, setStep] = useState(0);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [finished, setFinished] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  if (sorted.length === 0) return <p className="text-sm text-ink-500">No questions yet.</p>;

  const reviewStep = sorted.length;
  const onReview = step >= reviewStep;
  const current = sorted[step];
  const answered = sorted.filter((q) => isAnswered(answers[q.id])).length;

  function go(to: number) {
    setFinished(false);
    setStep(to);
    queueMicrotask(() => heading.current?.focus());
  }
  function next() {
    if (!current) return;
    const problems = validateAnswer(current, answers[current.id]);
    setErrors((e) => ({ ...e, [current.id]: problems }));
    if (problems.length === 0) go(step + 1);
  }
  function finish() {
    const all = validateAll(sorted, answers);
    setErrors(all);
    const bad = sorted.findIndex((q) => all[q.id]?.length);
    if (bad >= 0) return go(bad);
    setFinished(true);
    queueMicrotask(() => heading.current?.focus());
  }
  function restart() {
    setAnswers(initialAnswers(sorted));
    setErrors({});
    go(0);
  }

  return (
    <div data-testid="interactive-preview">
      <div
        role="note"
        className="mb-3 flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900"
      >
        <Eye aria-hidden className="mt-0.5 size-4 shrink-0" />
        <p>
          <strong>Preview mode.</strong> Try the questionnaire as a participant would. Nothing you enter is
          submitted, saved or counted.
        </p>
      </div>

      <div className="rounded-2xl bg-forest-950 p-3 text-white sm:p-5">
        <div className="mb-3 flex items-center justify-between text-xs text-white/70">
          <span className="rounded-full bg-amber-300/90 px-2 py-0.5 font-semibold text-forest-950">
            PREVIEW
          </span>
          <span>
            {answered} of {sorted.length} answered
          </span>
        </div>
        <div className="glass-strong rounded-2xl p-4 sm:p-6">
          {finished ? (
            <div className="space-y-4" role="status">
              <h3 ref={heading} tabIndex={-1} className="font-display text-xl font-semibold outline-none">
                Preview complete
              </h3>
              <p className="text-sm text-white/80">
                A participant would now see a confirmation. In this preview nothing was submitted, no
                participation was recorded and no results changed.
              </p>
              <Button variant="glass" onClick={restart} icon={<RotateCcw aria-hidden className="size-4" />}>
                Start the preview again
              </Button>
            </div>
          ) : onReview ? (
            <div className="space-y-4">
              <h3 ref={heading} tabIndex={-1} className="font-display text-xl font-semibold outline-none">
                Review your answers
              </h3>
              <ol className="space-y-2">
                {sorted.map((q, i) => (
                  <li
                    key={q.id}
                    className="flex items-start justify-between gap-3 rounded-xl bg-white/5 px-3 py-2 ring-1 ring-white/10"
                  >
                    <div className="min-w-0 text-sm">
                      <p className="font-medium">
                        {i + 1}. {q.prompt}
                      </p>
                      <p className="mt-1 break-words text-white/75">{summarize(q, answers)}</p>
                      {errors[q.id]?.length ? (
                        <p className="mt-1 text-red-200">Needs attention: {errors[q.id]![0]}</p>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      className="shrink-0 text-sm text-leaf-300 underline"
                      onClick={() => go(i)}
                    >
                      Edit<span className="sr-only"> answer {i + 1}</span>
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          ) : (
            current && (
              <QuestionField
                key={current.id}
                headingRef={heading}
                question={current}
                value={answers[current.id] ?? { kind: "choice", selected: [] }}
                onChange={(v) => {
                  setAnswers((a) => ({ ...a, [current.id]: v }));
                  if (errors[current.id]?.length)
                    setErrors((e) => ({ ...e, [current.id]: validateAnswer(current, v) }));
                }}
                errors={errors[current.id] ?? []}
                index={step}
                total={sorted.length}
              />
            )
          )}

          {!finished && (
            <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
              <Button
                variant="glass"
                onClick={() => go(Math.max(0, step - 1))}
                disabled={step === 0}
                icon={<ArrowLeft aria-hidden className="size-4" />}
              >
                Back
              </Button>
              {onReview ? (
                <Button onClick={finish} icon={<CheckCircle2 aria-hidden className="size-4" />}>
                  Finish preview
                </Button>
              ) : (
                <Button onClick={next}>
                  {step === sorted.length - 1 ? "Review" : "Next"}{" "}
                  <ArrowRight aria-hidden className="size-4" />
                </Button>
              )}
            </div>
          )}
        </div>

        <nav aria-label="Preview questions" className="mt-3 flex flex-wrap justify-center gap-1.5">
          {sorted.map((q, i) => (
            <button
              key={q.id}
              type="button"
              onClick={() => go(i)}
              aria-current={!finished && i === step ? "step" : undefined}
              aria-label={`Preview question ${i + 1}${isAnswered(answers[q.id]) ? ", answered" : ""}`}
              className={cn(
                "flex size-8 items-center justify-center rounded-full text-xs font-semibold ring-1",
                !finished && i === step
                  ? "bg-leaf-500 text-forest-950 ring-leaf-300"
                  : isAnswered(answers[q.id])
                    ? "bg-white/15 ring-white/25"
                    : "ring-white/25",
              )}
            >
              {i + 1}
            </button>
          ))}
        </nav>
      </div>
    </div>
  );
}
