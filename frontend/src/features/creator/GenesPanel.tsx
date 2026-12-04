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
import { QUESTION_TYPE_LABEL } from "@/lib/format";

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
    <div className="space-y-5">
      <Alert tone="warning" title="AI-generated content may be inaccurate">
        Review every question before using it. Your description is sent to Google&apos;s Gemini service to
        write the draft, so don&apos;t enter personal or confidential information. Nothing is saved until you
        choose &ldquo;Use this draft&rdquo;.
      </Alert>

      <form
        className="space-y-5"
        noValidate
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          start();
        }}
      >
        <Field
          label="What is the survey about?"
          required
          error={fe.prompt}
          hint={`${prompt.trim().length}/${MAX_PROMPT} characters. Describe the topic and what you want to learn.`}
        >
          {({ id, describedBy, invalid }) => (
            <Textarea
              id={id}
              rows={4}
              maxLength={MAX_PROMPT}
              value={prompt}
              placeholder="e.g. Students' satisfaction with library study spaces and opening hours"
              onChange={(e) => setPrompt(e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Number of questions" required error={fe.question_count} hint={`1 to ${MAX_COUNT}.`}>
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
        <Field
          label="Target audience"
          error={fe.audience}
          hint="Helps the wording only. Eligibility is set separately in the builder."
        >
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
            <div className="flex justify-end">
              <Button
                type="submit"
                loading={generate.isPending}
                disabled={!canGenerate}
                className="w-full sm:w-auto"
              >
                {!generate.isPending && <Sparkles className="size-4" aria-hidden />}
                {generate.isPending ? "Generating…" : "Generate survey"}
              </Button>
            </div>
          </>
        )}
      </form>

      {generate.isPending && (
        <p role="status" className="flex items-center gap-2 text-sm text-ink-700">
          <Loader2 className="size-4 animate-spin" aria-hidden /> GENES is drafting your survey. This can take
          up to a minute.
        </p>
      )}

      {draft && (
        <section
          aria-label="Generated survey preview"
          className="space-y-4 rounded-2xl border border-leaf-600/25 bg-leaf-50/60 p-3 wrap-anywhere sm:p-5"
        >
          <header>
            <p className="text-xs font-semibold uppercase tracking-wide text-leaf-700">
              Generated draft (not saved)
            </p>
            <h2 className="mt-1 text-lg font-semibold text-ink-900">{draft.title}</h2>
            {draft.description && <p className="mt-1 text-sm text-ink-700">{draft.description}</p>}
          </header>
          <ol className="space-y-3">
            {draft.questions.map((q, i) => (
              <li key={i} className="rounded-xl border border-mist-200 bg-white p-4">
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
                  <ul className="mt-2 list-disc space-y-0.5 pl-5 text-sm text-ink-700">
                    {q.options.map((o) => (
                      <li key={o}>{o}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
          {accept.isError && (
            <Alert tone="error" live title="Couldn't create the draft">
              {errorMessage(accept.error)}
            </Alert>
          )}
          {failure}
          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
            <Button type="button" variant="ghost" disabled={busy} onClick={onCreateManually}>
              Create manually instead
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={!canGenerate}
              loading={generate.isPending}
              onClick={start}
            >
              {!generate.isPending && <RefreshCw className="size-4" aria-hidden />}
              {generate.isPending ? "Generating…" : "Regenerate"}
            </Button>
            <Button
              type="button"
              loading={accept.isPending}
              disabled={busy}
              onClick={() => accept.mutate(draft)}
            >
              Use this draft
            </Button>
          </div>
          <p className="text-xs text-ink-600">
            You&apos;ll review and edit everything in the builder. Eligibility, schedule and publishing stay
            in your hands.
          </p>
        </section>
      )}
    </div>
  );
}
