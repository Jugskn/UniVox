/**
 * Results presentation. Draws only what the latest authoritative REST answer released:
 * no tooltips, hidden attributes or cached copies carry figures; a suppressed survey or
 * question shows a notice and no numbers at all (not even zero).
 */
import { EyeOff, MessageSquareQuote, Radio, RefreshCw, ShieldCheck, WifiOff } from "lucide-react";
import { useState } from "react";

import { ApiError, errorMessage } from "@/api/errors";
import type { QuestionResult, ResultsDocument } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Feedback";
import { AUDIENCE_LABEL, QUESTION_TYPE_LABEL, cn, formatNumber, formatPercent } from "@/lib/format";
import type { ConnectionState } from "@/realtime/ResultsSocket";
import type { LiveResultsState } from "./useLiveResults";

export type Tone = "dark" | "light";

const UNAVAILABLE_COPY: Record<string, string> = {
  not_open: "Results appear once the survey opens.",
  authentication_required: "Sign in with your university account to see these results.",
  audience_restricted:
    "The organizers share these results with a restricted audience that does not include you.",
  after_closing: "Results will be released when the survey closes.",
  after_participation: "Results are shown to participants after they submit their own answers.",
  not_found: "This survey isn't available to you.",
};

export function unavailableMessage(reason: string | null, audience?: string): string {
  if (reason === "audience_restricted" && audience) {
    return `Results are shared with: ${AUDIENCE_LABEL[audience] ?? audience}. You are not in that audience.`;
  }
  return (reason && UNAVAILABLE_COPY[reason]) || "Results are not available to you right now.";
}

export function ConnectionIndicator({
  state,
  tone,
  onRetry,
  verifiedAt,
}: {
  state: ConnectionState;
  tone: Tone;
  onRetry: () => void;
  verifiedAt: Date | null;
}) {
  const dark = tone === "dark";
  const time = verifiedAt?.toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
  let content;
  if (state === "open") {
    content = (
      <>
        <Radio aria-hidden className="size-4 text-leaf-500" />
        <span>Live updates on</span>
      </>
    );
  } else if (state === "connecting" || state === "idle") {
    content = (
      <>
        <Spinner label="Connecting" className="[&_svg]:size-4" />
        <span>Connecting to live updates…</span>
      </>
    );
  } else if (state === "reconnecting") {
    content = (
      <>
        <RefreshCw aria-hidden className="size-4 animate-spin" />
        <span>Live updates interrupted — reconnecting.{time && ` Figures verified at ${time}.`}</span>
      </>
    );
  } else if (state === "offline") {
    content = (
      <>
        <WifiOff aria-hidden className="size-4" />
        <span>You are offline. Results are hidden until the connection returns.</span>
      </>
    );
  } else if (state === "failed") {
    content = (
      <>
        <WifiOff aria-hidden className="size-4" />
        <span>
          Live updates unavailable.{time && ` Figures verified at ${time}; they may be out of date.`}
        </span>
        <button type="button" onClick={onRetry} className="font-semibold underline underline-offset-2">
          Reconnect
        </button>
      </>
    );
  } else if (state === "unauthorized") {
    content = <span>Your session ended. Sign in again to keep seeing protected results.</span>;
  } else if (state === "forbidden") {
    content = <span>Live updates stopped because your access to this survey changed.</span>;
  } else return null;
  return (
    <div
      role="status"
      aria-live="polite"
      data-connection={state}
      className={cn(
        "inline-flex flex-wrap items-center gap-2 rounded-full px-3 py-1.5 text-xs font-medium",
        dark
          ? "bg-white/10 text-white/90 ring-1 ring-white/15"
          : "bg-mist-100 text-ink-700 ring-1 ring-mist-200",
      )}
    >
      {content}
    </div>
  );
}

export function PrivacyNotice({
  tone,
  minimum,
  scope = "survey",
}: {
  tone: Tone;
  minimum: number;
  scope?: "survey" | "question";
}) {
  const dark = tone === "dark";
  return (
    <div
      className={cn(
        "flex gap-3 rounded-xl border px-4 py-3 text-sm",
        dark ? "border-white/20 bg-forest-950/40 text-white/90" : "border-mist-200 bg-mist-50 text-ink-700",
      )}
      data-testid={scope === "survey" ? "results-withheld" : "question-withheld"}
    >
      <ShieldCheck aria-hidden className={cn("size-5 shrink-0", dark ? "text-leaf-400" : "text-leaf-700")} />
      <p>
        {scope === "survey"
          ? `Results are withheld until at least ${minimum} people have responded. This protects respondents in small groups.`
          : `Withheld: fewer than ${minimum} people answered this question.`}
      </p>
    </div>
  );
}

function Bar({ percent, tone }: { percent: number; tone: Tone }) {
  return (
    <div
      aria-hidden
      className={cn(
        "h-2 w-full overflow-hidden rounded-full",
        tone === "dark" ? "bg-white/15" : "bg-mist-100",
      )}
    >
      <div
        className="h-full rounded-full bg-leaf-500"
        style={{ width: `${Math.max(0, Math.min(100, percent))}%` }}
      />
    </div>
  );
}

function OptionsChart({ q, tone }: { q: QuestionResult; tone: Tone }) {
  const options = q.options ?? [];
  const sub = tone === "dark" ? "text-white/70" : "text-ink-500";
  return (
    <>
      <ul className="space-y-3">
        {options.map((o) => (
          <li key={o.id}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
              <span className="min-w-0 break-words">{o.label}</span>
              <span className="shrink-0 tabular-nums">
                <span className="font-semibold">{formatPercent(o.percent)}</span>{" "}
                <span className={sub}>({formatNumber(o.count)})</span>
              </span>
            </div>
            <Bar percent={o.percent} tone={tone} />
          </li>
        ))}
      </ul>
      {q.question_type === "MULTIPLE_CHOICE" && (
        <p className={cn("mt-3 text-xs", sub)}>
          {q.note || "Respondents could pick several options, so percentages can add up to more than 100%."}
        </p>
      )}
      <DataTable
        tone={tone}
        caption={`${q.prompt} — counts and percentages`}
        head={["Option", "Count", "Percent of answers"]}
        rows={options.map((o) => [o.label, formatNumber(o.count), formatPercent(o.percent)])}
      />
    </>
  );
}

function RatingChart({ q, tone }: { q: QuestionResult; tone: Tone }) {
  const r = q.rating;
  if (!r) return null;
  const sub = tone === "dark" ? "text-white/70" : "text-ink-500";
  return (
    <>
      <dl className="mb-4 flex flex-wrap gap-6 text-sm">
        <div>
          <dt className={sub}>Mean</dt>
          <dd className="font-display text-2xl font-semibold">{r.mean != null ? r.mean.toFixed(2) : "—"}</dd>
        </div>
        <div>
          <dt className={sub}>Median</dt>
          <dd className="font-display text-2xl font-semibold">
            {r.median != null ? r.median.toFixed(1) : "—"}
          </dd>
        </div>
        <div>
          <dt className={sub}>Scale</dt>
          <dd className="font-display text-2xl font-semibold">
            {r.scale.min}–{r.scale.max}
          </dd>
        </div>
      </dl>
      <ul className="space-y-2">
        {r.distribution.map((d) => (
          <li key={d.value} className="grid grid-cols-[3.5rem_1fr_auto] items-center gap-3 text-sm">
            <span className="tabular-nums">
              {d.value} <span aria-hidden>★</span>
              <span className="sr-only">stars</span>
            </span>
            <Bar percent={d.percent} tone={tone} />
            <span className="tabular-nums">
              {formatPercent(d.percent)} <span className={sub}>({formatNumber(d.count)})</span>
            </span>
          </li>
        ))}
      </ul>
      <DataTable
        tone={tone}
        caption={`${q.prompt} — rating distribution`}
        head={["Rating", "Count", "Percent"]}
        rows={r.distribution.map((d) => [String(d.value), formatNumber(d.count), formatPercent(d.percent)])}
      />
    </>
  );
}

function DataTable({
  caption,
  head,
  rows,
  tone,
}: {
  caption: string;
  head: string[];
  rows: string[][];
  tone: Tone;
}) {
  return (
    <details className="mt-3 text-sm">
      <summary
        className={cn(
          "cursor-pointer text-xs font-medium",
          tone === "dark" ? "text-leaf-300" : "text-leaf-700",
        )}
      >
        View as table
      </summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              {head.map((h) => (
                <th key={h} scope="col" className="py-1 pr-4 font-semibold">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row[0]}
                className={tone === "dark" ? "border-t border-white/10" : "border-t border-mist-200"}
              >
                {row.map((cell, i) =>
                  i === 0 ? (
                    <th key={i} scope="row" className="py-1 pr-4 font-normal">
                      {cell}
                    </th>
                  ) : (
                    <td key={i} className="py-1 pr-4 tabular-nums">
                      {cell}
                    </td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export type TextLoader = (
  questionId: string,
  page: number,
) => Promise<{ count: number; next: string | null; results: { text: string; redacted?: string[] }[] }>;

function TextAnswers({
  q,
  tone,
  loadText,
  label,
}: {
  q: QuestionResult;
  tone: Tone;
  loadText?: TextLoader;
  label: string;
}) {
  const [items, setItems] = useState<{ text: string; redacted?: string[] }[] | null>(null);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sub = tone === "dark" ? "text-white/70" : "text-ink-500";
  const answerCount = q.text?.answer_count ?? q.answered;

  async function fetchPage(next: number) {
    if (!loadText) return;
    setBusy(true);
    setError(null);
    try {
      const data = await loadText(q.id, next);
      setItems((prev) => (next === 1 ? data.results : [...(prev ?? []), ...data.results]));
      setHasMore(Boolean(data.next));
      setPage(next);
    } catch (e) {
      setItems(null);
      setError(
        e instanceof ApiError && e.code === "results_not_available"
          ? "These answers are withheld for privacy right now."
          : errorMessage(e),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 text-sm">
      <p>
        <span className="font-semibold tabular-nums">
          {answerCount != null ? formatNumber(answerCount) : "—"}
        </span>{" "}
        <span className={sub}>written answers counted.</span>
        {q.text && q.text.public_excerpts > 0 && (
          <span className={sub}>
            {" "}
            {formatNumber(q.text.public_excerpts)} approved for public display after moderation.
          </span>
        )}
      </p>
      {loadText && items === null && (
        <Button
          variant={tone === "dark" ? "glass" : "secondary"}
          size="sm"
          onClick={() => fetchPage(1)}
          loading={busy}
          icon={<MessageSquareQuote aria-hidden className="size-4" />}
        >
          {label}
        </Button>
      )}
      {error && <p className={tone === "dark" ? "text-red-200" : "text-red-700"}>{error}</p>}
      {items && items.length === 0 && <p className={sub}>No answers to show.</p>}
      {items && items.length > 0 && (
        <ul className="space-y-2">
          {items.map((item, i) => (
            <li
              key={i}
              className={cn(
                "rounded-xl px-4 py-3 whitespace-pre-wrap",
                tone === "dark" ? "bg-white/8 ring-1 ring-white/10" : "bg-mist-50 ring-1 ring-mist-200",
              )}
            >
              {item.text}
              {item.redacted && item.redacted.length > 0 && (
                <p className={cn("mt-1 text-xs", sub)}>Identifiers removed: {item.redacted.join(", ")}</p>
              )}
            </li>
          ))}
        </ul>
      )}
      {items && hasMore && (
        <Button
          variant={tone === "dark" ? "glass" : "secondary"}
          size="sm"
          onClick={() => fetchPage(page + 1)}
          loading={busy}
        >
          Load more
        </Button>
      )}
    </div>
  );
}

export function QuestionResultCard({
  q,
  tone,
  minimum,
  loadText,
  textLabel,
}: {
  q: QuestionResult;
  tone: Tone;
  minimum: number;
  loadText?: TextLoader;
  textLabel: string;
}) {
  const dark = tone === "dark";
  const isText = q.question_type === "SHORT_TEXT" || q.question_type === "LONG_TEXT";
  return (
    <article
      className={cn("rounded-2xl p-5", dark ? "glass" : "panel")}
      aria-labelledby={`q-${q.id}`}
      data-testid="question-result"
    >
      <header className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p
            className={cn(
              "text-xs font-medium uppercase tracking-wide",
              dark ? "text-leaf-300" : "text-leaf-700",
            )}
          >
            Question {q.position} · {QUESTION_TYPE_LABEL[q.question_type] ?? q.question_type}
          </p>
          <h3 id={`q-${q.id}`} className="mt-1 text-base font-semibold break-words">
            {q.prompt}
          </h3>
        </div>
        {!q.suppressed && q.answered != null && (
          <span className={cn("text-xs", dark ? "text-white/70" : "text-ink-500")}>
            {formatNumber(q.answered)} answered
          </span>
        )}
      </header>
      {q.suppressed ? (
        <PrivacyNotice tone={tone} minimum={minimum} scope="question" />
      ) : isText ? (
        <TextAnswers q={q} tone={tone} loadText={loadText} label={textLabel} />
      ) : q.question_type === "RATING" ? (
        <RatingChart q={q} tone={tone} />
      ) : (
        <OptionsChart q={q} tone={tone} />
      )}
    </article>
  );
}

export function ResultsBody({
  state,
  tone,
  audience,
  loadText,
  textLabel = "Show public comments",
  onRetryLive,
  onRefresh,
}: {
  state: LiveResultsState;
  tone: Tone;
  audience?: string;
  loadText?: TextLoader;
  textLabel?: string;
  onRetryLive: () => void;
  onRefresh: () => void;
}) {
  const dark = tone === "dark";
  const doc: ResultsDocument | null = state.doc;
  return (
    <section aria-labelledby="results-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="results-heading" className="font-display text-xl font-semibold">
          Results
        </h2>
        <ConnectionIndicator
          state={state.connection}
          tone={tone}
          onRetry={onRetryLive}
          verifiedAt={state.verifiedAt}
        />
      </div>

      {state.phase === "loading" && !doc && <Spinner label="Loading results" />}

      {state.phase === "unavailable" && (
        <div
          data-testid="results-unavailable"
          className={cn(
            "flex gap-3 rounded-xl border px-4 py-3 text-sm",
            dark ? "border-white/20 bg-forest-950/40" : "border-mist-200 bg-mist-50",
          )}
        >
          <EyeOff aria-hidden className="size-5 shrink-0" />
          <p>{unavailableMessage(state.unavailableReason, audience)}</p>
        </div>
      )}

      {state.phase === "error" && !doc && (
        <div
          className={cn(
            "rounded-xl border px-4 py-3 text-sm",
            dark ? "border-red-300/40 bg-red-500/10" : "border-red-200 bg-red-50 text-red-900",
          )}
          role="alert"
        >
          <p>
            {errorMessage(state.error, "We couldn't load the results.")} Figures are hidden until they can be
            verified.
          </p>
          <button type="button" className="mt-1 font-semibold underline" onClick={onRefresh}>
            Try again
          </button>
        </div>
      )}

      {doc && doc.suppressed && <PrivacyNotice tone={tone} minimum={doc.respondents.minimum} />}

      {doc && !doc.suppressed && (
        <div className="space-y-4" data-testid="results-released" key={state.generation}>
          <div
            className={cn(
              "flex flex-wrap items-baseline gap-x-6 gap-y-1 text-sm",
              dark ? "text-white/85" : "text-ink-700",
            )}
          >
            <p>
              <span className="font-display text-2xl font-semibold" data-testid="respondent-count">
                {doc.respondents.count != null ? formatNumber(doc.respondents.count) : "—"}
              </span>{" "}
              respondents
            </p>
            <p>{doc.source === "FINAL_SNAPSHOT" ? "Final results (frozen at closing)" : "Live results"}</p>
            {doc.access.oversight && <p>Oversight view (organizers and administrators)</p>}
          </div>
          {doc.questions.map((q) => (
            <QuestionResultCard
              key={q.id}
              q={q}
              tone={tone}
              minimum={doc.respondents.minimum}
              loadText={loadText}
              textLabel={textLabel}
            />
          ))}
        </div>
      )}

      {doc && (
        <div className={cn("space-y-1 text-xs leading-relaxed", dark ? "text-white/65" : "text-ink-500")}>
          {doc.methodology_note && <p>{doc.methodology_note}</p>}
          {doc.basis_note && <p>{doc.basis_note}</p>}
        </div>
      )}
    </section>
  );
}
