/**
 * Focused questionnaire: one question at a time, then a review step. Submits the whole
 * questionnaire once (POST with an Idempotency-Key, reused on manual retry) or replaces it
 * (PUT revision). Nothing is saved locally: there is no draft-answer storage.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, CheckCircle2, Send } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useBlocker, useNavigate, useParams } from "react-router";

import { surveysApi } from "@/api/endpoints";
import { ApiError, NetworkError, errorMessage } from "@/api/errors";
import type { QuestionRead } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { cn, newIdempotencyKey } from "@/lib/format";
import {
  initialAnswers,
  isAnswered,
  sameAnswers,
  serverAnswerErrors,
  toSubmission,
  validateAll,
  validateAnswer,
  type Answers,
} from "./answers";
import { QuestionField } from "./QuestionField";

const REFUSALS: Record<string, string> = {
  already_submitted: "You have already answered this survey. Each member can answer once.",
  survey_not_accepting: "This survey is no longer accepting responses.",
  not_eligible: "You are not eligible to answer this survey.",
  membership_required: "An active university membership record is required to answer.",
  revision_not_allowed: "Revisions are not allowed for this survey right now.",
  no_submission: "There is no current response to revise.",
};

export function QuestionnairePage({ mode }: { mode: "answer" | "revise" }) {
  const { id = "" } = useParams();
  const { viewerKey } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const survey = useQuery({
    queryKey: ["survey", viewerKey, id],
    queryFn: ({ signal }) => surveysApi.detail(id, { signal }),
  });
  const own = useQuery({
    queryKey: ["own-response", viewerKey, id],
    queryFn: () => surveysApi.ownResponse(id),
    enabled: mode === "revise",
    gcTime: 0,
    retry: false,
  });

  const questions: QuestionRead[] = useMemo(
    () => [...(survey.data?.questions ?? [])].sort((a, b) => a.position - b.position),
    [survey.data],
  );
  const ready = survey.isSuccess && (mode === "answer" || own.isSuccess);

  const [answers, setAnswers] = useState<Answers>({});
  const [baseline, setBaseline] = useState<Answers>({});
  const [step, setStep] = useState(0);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);
  const idempotencyKey = useRef(newIdempotencyKey());
  const heading = useRef<HTMLHeadingElement>(null);
  const initialized = useRef(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    if (!ready || initialized.current) return;
    initialized.current = true;
    const start = initialAnswers(questions, mode === "revise" ? own.data?.answers : undefined);
    setAnswers(start);
    setBaseline(start);
    setLoaded(true);
  }, [ready, questions, mode, own.data]);

  const reviewStep = questions.length;
  const onReview = step >= reviewStep;
  const dirty = loaded && !sameAnswers(answers, baseline);

  useEffect(() => {
    if (initialized.current) heading.current?.focus();
  }, [step]);

  useEffect(() => {
    if (!dirty || done) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty, done]);

  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !done && !submitting && currentLocation.pathname !== nextLocation.pathname,
  );

  if (survey.isPending || (mode === "revise" && own.isPending))
    return <PageLoader label="Loading questionnaire" />;
  if (survey.isError)
    return (
      <Wrap>
        <ErrorState dark error={survey.error} onRetry={() => survey.refetch()} />
      </Wrap>
    );
  if (mode === "revise" && own.isError)
    return (
      <Wrap>
        <Alert dark tone="warning" title="Nothing to revise">
          {errorMessage(own.error)}
        </Alert>
        <ButtonLink to={`/surveys/${id}`} variant="glass" className="mt-4">
          Back to survey
        </ButtonLink>
      </Wrap>
    );

  const s = survey.data!;
  if (!s.questions_available || questions.length === 0)
    return (
      <Wrap>
        <Alert dark tone="info" title="Questions are not available">
          This survey's questions are shown once it opens.
        </Alert>
        <ButtonLink to={`/surveys/${id}`} variant="glass" className="mt-4">
          Back to survey
        </ButtonLink>
      </Wrap>
    );

  const current = questions[step];
  const answeredCount = questions.filter((q) => isAnswered(answers[q.id])).length;
  const progress = Math.round((Math.min(step, reviewStep) / reviewStep) * 100);

  function goNext() {
    if (!current) return;
    const problems = validateAnswer(current, answers[current.id]);
    setErrors((e) => ({ ...e, [current.id]: problems }));
    if (problems.length === 0) setStep((n) => n + 1);
  }

  async function submit() {
    const all = validateAll(questions, answers);
    setErrors(all);
    const firstBad = questions.findIndex((q) => all[q.id]?.length);
    if (firstBad >= 0) {
      setStep(firstBad);
      setGeneral("Some answers need attention before you can submit.");
      return;
    }
    setSubmitting(true);
    setGeneral(null);
    setRefusal(null);
    try {
      const body = toSubmission(questions, answers);
      if (mode === "answer") await surveysApi.submit(id, body, idempotencyKey.current);
      else await surveysApi.revise(id, body);
      setDone(true);
      await queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
      navigate(`/surveys/${id}`, {
        replace: true,
        state: { flash: mode === "answer" ? "submitted" : "revised" },
      });
    } catch (error) {
      if (error instanceof ApiError && error.code === "validation_error") {
        const { perQuestion, general: g } = serverAnswerErrors(error.details);
        setErrors(perQuestion);
        const bad = questions.findIndex((q) => perQuestion[q.id]?.length);
        if (bad >= 0) setStep(bad);
        setGeneral(g.length ? g.join(" ") : "Some answers were not accepted. Please review them.");
      } else if (error instanceof ApiError && REFUSALS[error.code]) {
        setRefusal(REFUSALS[error.code]!);
      } else if (error instanceof NetworkError) {
        setGeneral(
          mode === "answer"
            ? "We could not confirm your submission because the connection failed. Try again: retrying is safe and will not count you twice."
            : "We could not confirm your revision because the connection failed. Try again.",
        );
      } else {
        setGeneral(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-6 sm:py-10">
      <Link
        to={`/surveys/${id}`}
        className="inline-flex items-center gap-1.5 text-sm text-white/75 hover:text-white"
      >
        <ArrowLeft aria-hidden className="size-4" /> {s.title}
      </Link>
      <div className="mt-4">
        <div className="flex items-center justify-between text-xs text-white/70">
          <span>{mode === "revise" ? "Revising your response" : "Answering"}</span>
          <span>
            {answeredCount} of {questions.length} answered
          </span>
        </div>
        <div
          className="mt-2 h-1.5 rounded-full bg-white/15"
          role="progressbar"
          aria-label="Progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={progress}
        >
          <div className="h-full rounded-full bg-leaf-500 transition-all" style={{ width: `${progress}%` }} />
        </div>
      </div>

      <div className="glass-strong mt-6 rounded-3xl p-5 sm:p-8">
        {refusal ? (
          <div className="space-y-4">
            <Alert dark tone="warning" title="Your answers were not saved" live>
              {refusal}
            </Alert>
            <ButtonLink to={`/surveys/${id}`} variant="glass">
              Back to survey
            </ButtonLink>
          </div>
        ) : onReview ? (
          <div className="space-y-5">
            <h2 ref={heading} tabIndex={-1} className="font-display text-2xl font-semibold outline-none">
              Review your answers
            </h2>
            <ol className="space-y-3">
              {questions.map((q, i) => (
                <li
                  key={q.id}
                  className="flex items-start justify-between gap-3 rounded-xl bg-white/5 px-4 py-3 ring-1 ring-white/10"
                >
                  <div className="min-w-0 text-sm">
                    <p className="font-medium">
                      {i + 1}. {q.prompt}
                    </p>
                    <p className="mt-1 break-words text-white/75">{summarize(q, answers)}</p>
                    {errors[q.id]?.length ? <p className="mt-1 text-red-200">⚠ {errors[q.id]![0]}</p> : null}
                  </div>
                  <button
                    type="button"
                    className="shrink-0 text-sm text-leaf-300 underline"
                    onClick={() => setStep(i)}
                  >
                    Edit<span className="sr-only"> answer {i + 1}</span>
                  </button>
                </li>
              ))}
            </ol>
            <p className="text-xs text-white/65">
              Your answers are stored without your name. Organizers see only combined results, and only once
              at least five people have answered.
              {mode === "answer" &&
                !s.allow_response_revision &&
                " This survey does not allow revisions after you submit."}
            </p>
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
              total={questions.length}
            />
          )
        )}

        {general && !refusal && (
          <Alert dark tone="error" className="mt-5" live>
            {general}
          </Alert>
        )}

        {!refusal && (
          <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
            <Button
              variant="glass"
              onClick={() => setStep((n) => Math.max(0, n - 1))}
              disabled={step === 0 || submitting}
              icon={<ArrowLeft aria-hidden className="size-4" />}
            >
              Back
            </Button>
            {onReview ? (
              <Button
                onClick={submit}
                loading={submitting}
                size="lg"
                icon={<Send aria-hidden className="size-4" />}
              >
                {submitting ? "Submitting…" : mode === "revise" ? "Save revision" : "Submit answers"}
              </Button>
            ) : (
              <Button onClick={goNext}>
                {step === questions.length - 1 ? "Review" : "Next"}{" "}
                <ArrowRight aria-hidden className="size-4" />
              </Button>
            )}
          </div>
        )}
      </div>

      <nav aria-label="Questions" className="mt-5 flex flex-wrap justify-center gap-1.5">
        {questions.map((q, i) => (
          <button
            key={q.id}
            type="button"
            onClick={() => setStep(i)}
            aria-current={i === step ? "step" : undefined}
            aria-label={`Question ${i + 1}${isAnswered(answers[q.id]) ? ", answered" : ""}${errors[q.id]?.length ? ", needs attention" : ""}`}
            className={cn(
              "flex size-8 items-center justify-center rounded-full text-xs font-semibold ring-1",
              i === step
                ? "bg-leaf-500 text-forest-950 ring-leaf-300"
                : isAnswered(answers[q.id])
                  ? "bg-white/15 ring-white/25"
                  : "ring-white/25",
              errors[q.id]?.length ? "ring-2 ring-red-300" : false,
            )}
          >
            {i + 1}
          </button>
        ))}
        <button
          type="button"
          onClick={() => setStep(reviewStep)}
          aria-label="Review step"
          aria-current={onReview ? "step" : undefined}
          className={cn(
            "flex h-8 items-center gap-1 rounded-full px-3 text-xs font-semibold ring-1 ring-white/25",
            onReview && "bg-leaf-500 text-forest-950",
          )}
        >
          <CheckCircle2 aria-hidden className="size-3.5" /> Review
        </button>
      </nav>

      <Dialog
        open={blocker.state === "blocked"}
        onClose={() => blocker.reset?.()}
        title="Leave without submitting?"
        description="Your answers are not saved anywhere until you submit them."
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => blocker.reset?.()}>
              Keep answering
            </Button>
            <Button variant="danger" onClick={() => blocker.proceed?.()}>
              Leave and discard
            </Button>
          </>
        }
      >
        <p className="text-sm text-ink-700">If you leave now, the answers on this page are lost.</p>
      </Dialog>
    </div>
  );
}

function Wrap({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-2xl px-4 py-10">{children}</div>;
}

function summarize(q: QuestionRead, answers: Answers): string {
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
