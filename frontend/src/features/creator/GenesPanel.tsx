import { useMutation } from "@tanstack/react-query";
import { Loader2, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { creatorApi, genesApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type {
  CreatorQuestion,
  CreatorSurvey,
  GeneratedQuestion,
  GeneratedSurvey,
  SurveyLanguage,
} from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { QUESTION_TYPE_LABEL, cn } from "@/lib/format";

const MAX_PROMPT = 1500;
const MAX_COUNT = 25;

/** Question body for the ordinary builder API: only what applies to the type. */
export function toQuestionBody(q: GeneratedQuestion): Partial<CreatorQuestion> {
  const body: Partial<CreatorQuestion> = {
    prompt: q.prompt,
    help_text: q.help_text,
    question_type: q.question_type,
    is_required: q.is_required,
  };
  if (q.question_type === "SINGLE_CHOICE" || q.question_type === "MULTIPLE_CHOICE") {
    body.options = q.options.map((label) => ({ label }));
  }
  if (q.question_type === "MULTIPLE_CHOICE") {
    if (q.min_selections != null) body.min_selections = q.min_selections;
    if (q.max_selections != null) body.max_selections = q.max_selections;
  }
  if ((q.question_type === "SHORT_TEXT" || q.question_type === "LONG_TEXT") && q.text_max_length != null) {
    body.text_max_length = q.text_max_length;
  }
  return body;
}

/**
 * Save an accepted draft through the ordinary creator endpoints. It always makes a NEW draft
 * (never touches existing ones); if a question fails, the half-made draft is removed again.
 */
export async function saveGeneratedDraft(
  organization: string,
  draft: GeneratedSurvey,
): Promise<CreatorSurvey> {
  const survey = await creatorApi.create({
    organization,
    title: draft.title,
    description: draft.description,
    language: draft.language,
  });
  try {
    for (const question of draft.questions) {
      await creatorApi.addQuestion(survey.id, toQuestionBody(question));
    }
  } catch (error) {
    await creatorApi.remove(survey.id).catch(() => undefined);
    throw error;
  }
  return survey;
}

/** Configuration problems: only an administrator can fix these. */
const SETUP_CODES = new Set(["genes_unavailable", "genes_model_unavailable"]);

const FAILURE_TITLES: Record<string, string> = {
  genes_unavailable: "GENES has a setup problem",
  genes_model_unavailable: "GENES has a setup problem",
  genes_quota_exhausted: "The free GENES quota is used up",
  genes_refused: "GENES declined this request",
  genes_limit_reached: "Hourly GENES allowance reached",
  genes_cooldown: "GENES is paused for a moment",
  throttled: "GENES is paused for a moment",
  genes_in_progress: "GENES is still working",
};

/** Seconds left of a server-announced cooldown; ``start`` begins (or clears) one. */
function useCooldown() {
  const [clock, setClock] = useState<{ until: number; now: number } | null>(null);
  useEffect(() => {
    if (!clock || clock.now >= clock.until) return;
    const timer = setTimeout(
      () => setClock({ until: clock.until, now: Date.now() }),
      Math.min(1000, clock.until - clock.now),
    );
    return () => clearTimeout(timer);
  }, [clock]);
  return {
    announced: clock !== null,
    remaining: clock ? Math.max(0, Math.ceil((clock.until - clock.now) / 1000)) : 0,
    start(seconds: number | null) {
      const now = Date.now();
      setClock(seconds ? { until: now + seconds * 1000, now } : null);
    },
  };
}

function countdown(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function GenesPanel({
  organization,
  onAccepted,
  onCreateManually,
}: {
  organization: string;
  onAccepted: (survey: CreatorSurvey) => void;
  onCreateManually: () => void;
}) {
  const [prompt, setPrompt] = useState("");
  const [count, setCount] = useState(8);
  const [language, setLanguage] = useState<SurveyLanguage>("en");
  const [audience, setAudience] = useState("");
  const [draft, setDraft] = useState<GeneratedSurvey | null>(null);

  const results = useRef<HTMLDivElement>(null);

  const cooldown = useCooldown();
  // Set synchronously, so a second click cannot start a request before the button disables.
  const running = useRef(false);

  const generate = useMutation({
    mutationFn: () =>
      genesApi.generate({
        organization,
        prompt: prompt.trim(),
        question_count: count,
        language,
        audience: audience.trim(),
      }),
    onMutate: () => cooldown.start(null),
    onSuccess: setDraft,
    onError: (error) => cooldown.start(error instanceof ApiError ? error.retryAfterSeconds : null),
    onSettled: () => {
      running.current = false;
    },
  });
  const accept = useMutation({
    mutationFn: (d: GeneratedSurvey) => saveGeneratedDraft(organization, d),
    onSuccess: onAccepted,
  });
  // Below lg the preview sits under the brief: bring a new draft into view.
  useEffect(() => {
    if (draft && window.matchMedia?.("(max-width: 1023px)").matches) {
      results.current?.scrollIntoView?.({ block: "start" });
    }
  }, [draft]);
  const fe = generate.error instanceof ApiError ? generate.error.fieldErrors : {};
  const valid = prompt.trim().length >= 10 && count >= 1 && count <= MAX_COUNT && !!organization;
  const busy = generate.isPending || accept.isPending;
  const canGenerate = valid && !busy && cooldown.remaining === 0;

  function start() {
    if (!canGenerate || running.current) return;
    running.current = true;
    generate.mutate();
  }

  const code = generate.error instanceof ApiError ? generate.error.code : "";
  const failure = generate.isError && !Object.keys(fe).length && (
    <div className="space-y-2">
      <Alert tone="error" live title={FAILURE_TITLES[code] ?? "GENES couldn't generate a draft"}>
        <p>{errorMessage(generate.error)}</p>
        {SETUP_CODES.has(code) && (
          <p>An administrator needs to fix this, so repeated attempts won&apos;t help.</p>
        )}
        <p>
          Your description and choices are kept.{" "}
          <button type="button" onClick={onCreateManually} className="text-left font-semibold underline">
            Create the survey manually
          </button>
        </p>
      </Alert>
      {cooldown.announced && (
        <p className="text-sm font-medium text-ink-800">
          {cooldown.remaining > 0
            ? `You can try again in ${countdown(cooldown.remaining)}.`
            : "You can try again now."}
        </p>
      )}
    </div>
  );

  return (
    // Wide screens: the brief on the left, what GENES returns beside it.
    <div className="grid grid-cols-1 gap-3 sm:gap-4 lg:grid-cols-[minmax(0,23rem)_minmax(0,1fr)] lg:items-start xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
      <form
        className="panel space-y-3 p-3 sm:p-4 lg:space-y-2.5"
        noValidate
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          start();
        }}
      >
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs leading-relaxed text-amber-950">
          <p className="font-semibold">AI-generated content may be inaccurate</p>
          <p>
            Review every question. Your description may be processed by Google Gemini or Groq, so don&apos;t
            enter personal or confidential information. Nothing is saved until you choose &ldquo;Use this
            draft&rdquo;.
          </p>
        </div>
        <Field
          label="What is the survey about?"
          required
          error={fe.prompt}
          hint={`${prompt.trim().length}/${MAX_PROMPT} characters · the topic and what you want to learn.`}
        >
          {({ id, describedBy, invalid }) => (
            <Textarea
              id={id}
              rows={3}
              maxLength={MAX_PROMPT}
              value={prompt}
              placeholder="e.g. Students' satisfaction with library study spaces and opening hours"
              onChange={(e) => setPrompt(e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <div className="grid grid-cols-2 items-start gap-3">
          <Field label={`Questions (1–${MAX_COUNT})`} required error={fe.question_count}>
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                type="number"
                min={1}
                max={MAX_COUNT}
                value={count}
                onChange={(e) => setCount(Number(e.target.value))}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
          <Field label="Survey language" error={fe.language}>
            {({ id, describedBy, invalid }) => (
              <Select
                id={id}
                value={language}
                onChange={(e) => setLanguage(e.target.value as SurveyLanguage)}
                aria-describedby={describedBy}
                invalid={invalid}
              >
                <option value="en">English</option>
                <option value="fil">Filipino</option>
                <option value="ceb">Cebuano</option>
              </Select>
            )}
          </Field>
        </div>
        <Field label="Target audience (wording only)" error={fe.audience}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={audience}
              maxLength={200}
              placeholder="e.g. First-year engineering students"
              onChange={(e) => setAudience(e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>

        {!draft && (
          <>
            {failure}
            <div>
              <Button type="submit" loading={generate.isPending} disabled={!canGenerate} className="w-full">
                {!generate.isPending && <Sparkles className="size-4" aria-hidden />}
                {generate.isPending ? "Generating…" : "Generate survey"}
              </Button>
            </div>
          </>
        )}
      </form>

      <div ref={results} className="min-w-0 scroll-mt-16 space-y-3 empty:hidden sm:scroll-mt-20">
        {generate.isPending && (
          <p
            role="status"
            className="flex items-center gap-2 rounded-xl border border-leaf-600/30 bg-emerald-50 px-4 py-3 text-sm text-ink-900"
          >
            <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden /> GENES is drafting your survey.
            This can take up to a minute.
          </p>
        )}
        {!draft && (
          <div
            className={cn(
              "hidden min-h-80 flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-ink-500/30 p-8 text-center lg:flex",
              generate.isPending && "animate-pulse",
            )}
          >
            <Sparkles aria-hidden className="size-7 text-leaf-700" />
            <p className="font-semibold text-ink-900">Your draft appears here</p>
            <p className="max-w-sm text-sm text-ink-500">
              Describe the topic, then generate. You can check every question here before anything is saved,
              and edit them all in the builder.
            </p>
          </div>
        )}

        {draft && (
          <section aria-label="Generated survey preview" className="panel wrap-anywhere">
            <header className="border-b border-mist-200 p-3 sm:px-5 sm:py-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-leaf-700">
                Generated draft (not saved)
              </p>
              <h2 className="mt-1 text-lg font-semibold text-ink-900">{draft.title}</h2>
              {draft.description && <p className="mt-1 text-sm text-ink-700">{draft.description}</p>}
            </header>
            <ol className="grid grid-cols-1 gap-2 p-3 sm:gap-3 sm:px-5 sm:py-4 2xl:grid-cols-2">
              {draft.questions.map((q, i) => (
                <li key={i} className="rounded-xl border border-mist-200 bg-mist-50/60 p-3">
                  <p className="text-sm font-medium text-ink-900">
                    {i + 1}. {q.prompt}
                  </p>
                  {q.help_text && <p className="mt-0.5 text-xs text-ink-600">{q.help_text}</p>}
                  <p className="mt-1 text-xs text-ink-600">
                    {QUESTION_TYPE_LABEL[q.question_type]} · {q.is_required ? "Required" : "Optional"}
                    {q.question_type === "MULTIPLE_CHOICE" &&
                      ` · choose ${q.min_selections ?? 1}–${q.max_selections ?? q.options.length}`}
                  </p>
                  {q.options.length > 0 && (
                    <ul className="mt-2 flex flex-wrap gap-1.5 text-xs text-ink-900">
                      {q.options.map((o) => (
                        <li
                          key={o}
                          className="max-w-full rounded-lg border border-mist-200 bg-white px-2 py-0.5"
                        >
                          {o}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ol>
            {(accept.isError || failure) && (
              <div className="space-y-3 px-3 pb-3 sm:px-5">
                {accept.isError && (
                  <Alert tone="error" live title="Couldn't create the draft">
                    {errorMessage(accept.error)}
                  </Alert>
                )}
                {failure}
              </div>
            )}
            <p className="flex flex-wrap items-center justify-between gap-x-3 px-3 pb-2 text-xs text-ink-500 sm:px-5">
              <span>Edit questions, eligibility, schedule and publishing in the builder.</span>
              <button
                type="button"
                disabled={busy}
                onClick={onCreateManually}
                className="min-h-10 font-semibold text-ink-700 underline disabled:opacity-50"
              >
                Create manually instead
              </button>
            </p>
            {/* Stays in reach while a long draft is reviewed. */}
            <div className="sticky bottom-0 z-10 flex justify-end gap-2 rounded-b-2xl border-t border-mist-200 bg-white px-3 py-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))] max-sm:*:flex-1 sm:px-5">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!canGenerate}
                loading={generate.isPending}
                onClick={start}
              >
                {!generate.isPending && <RefreshCw className="size-4" aria-hidden />}
                {generate.isPending ? "Generating…" : "Regenerate"}
              </Button>
              <Button
                type="button"
                size="sm"
                loading={accept.isPending}
                disabled={busy}
                onClick={() => accept.mutate(draft)}
              >
                Use this draft
              </Button>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
