import { Star } from "lucide-react";
import { useId } from "react";

import type { QuestionRead } from "@/api/types";
import { cn } from "@/lib/format";
import { ratingScale, selectionBounds, textMaxLength, type AnswerValue } from "./answers";

interface Props {
  question: QuestionRead;
  value: AnswerValue;
  onChange: (value: AnswerValue) => void;
  errors: string[];
  index: number;
  total: number;
  headingRef?: React.Ref<HTMLHeadingElement>;
}

const optionBase =
  "flex min-h-12 cursor-pointer items-center gap-3 rounded-xl border px-4 py-3 text-sm transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-leaf-400";

/** One question, rendered as an accessible fieldset with native inputs. */
export function QuestionField({ question: q, value, onChange, errors, index, total, headingRef }: Props) {
  const id = useId();
  const errorId = `${id}-errors`;
  const helpId = `${id}-help`;
  const describedBy =
    [q.help_text ? helpId : null, errors.length ? errorId : null].filter(Boolean).join(" ") || undefined;
  const invalid = errors.length > 0;

  let hint = "";
  if (q.question_type === "MULTIPLE_CHOICE") {
    const { min, max } = selectionBounds(q);
    hint = min === max ? `Select ${min}.` : `Select ${min} to ${max}.`;
  }

  return (
    <fieldset aria-describedby={describedBy} aria-invalid={invalid || undefined} className="space-y-4">
      <legend className="w-full">
        <span className="text-xs font-semibold tracking-wide text-leaf-300 uppercase">
          Question {index + 1} of {total} · {q.is_required ? "Required" : "Optional"}
        </span>
        <h2
          ref={headingRef}
          tabIndex={-1}
          className="mt-2 font-display text-xl leading-snug font-semibold text-white outline-none sm:text-2xl"
        >
          {q.prompt}
          {q.is_required && <span className="sr-only"> (required)</span>}
        </h2>
      </legend>
      {(q.help_text || hint) && (
        <p id={helpId} className="text-sm text-white/75">
          {q.help_text} {hint}
        </p>
      )}

      {(q.question_type === "SINGLE_CHOICE" || q.question_type === "MULTIPLE_CHOICE") &&
        value.kind === "choice" && (
          <div className="space-y-2.5">
            {q.options.map((o) => {
              const single = q.question_type === "SINGLE_CHOICE";
              const checked = value.selected.includes(o.id);
              const { max } = selectionBounds(q);
              const atMax = !single && !checked && value.selected.length >= max;
              return (
                <label
                  key={o.id}
                  className={cn(
                    optionBase,
                    checked
                      ? "border-leaf-400 bg-leaf-500/20 text-white"
                      : "border-white/20 bg-white/5 text-white/90 hover:bg-white/10",
                    atMax && "opacity-60",
                  )}
                >
                  <input
                    type={single ? "radio" : "checkbox"}
                    name={`q-${q.id}`}
                    value={o.id}
                    checked={checked}
                    disabled={atMax}
                    onChange={(e) => {
                      if (single) onChange({ kind: "choice", selected: [o.id] });
                      else
                        onChange({
                          kind: "choice",
                          selected: e.target.checked
                            ? [...value.selected, o.id]
                            : value.selected.filter((x) => x !== o.id),
                        });
                    }}
                    className="size-5 shrink-0 accent-leaf-500"
                  />
                  <span className="break-words">{o.label}</span>
                </label>
              );
            })}
            {q.question_type === "SINGLE_CHOICE" && !q.is_required && value.selected.length > 0 && (
              <button
                type="button"
                className="text-sm text-leaf-300 underline"
                onClick={() => onChange({ kind: "choice", selected: [] })}
              >
                Clear selection
              </button>
            )}
          </div>
        )}

      {q.question_type === "RATING" && value.kind === "rating" && (
        <div>
          <div
            className="flex flex-wrap gap-2"
            role="radiogroup"
            aria-label={`Rating from ${ratingScale(q).min} to ${ratingScale(q).max}`}
          >
            {Array.from(
              { length: ratingScale(q).max - ratingScale(q).min + 1 },
              (_, i) => ratingScale(q).min + i,
            ).map((n) => {
              const checked = value.value === n;
              return (
                <label
                  key={n}
                  className={cn(
                    "flex size-14 cursor-pointer flex-col items-center justify-center rounded-xl border text-base font-semibold has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-leaf-400",
                    checked
                      ? "border-leaf-400 bg-leaf-500/25 text-white"
                      : "border-white/20 bg-white/5 text-white/85 hover:bg-white/10",
                  )}
                >
                  <input
                    type="radio"
                    className="sr-only"
                    name={`q-${q.id}`}
                    value={n}
                    checked={checked}
                    onChange={() => onChange({ kind: "rating", value: n })}
                  />
                  <Star
                    aria-hidden
                    className={cn("size-4", checked ? "fill-leaf-400 text-leaf-400" : "text-white/50")}
                  />
                  <span>{n}</span>
                </label>
              );
            })}
          </div>
          <p className="mt-2 flex justify-between text-xs text-white/65" aria-hidden>
            <span>{ratingScale(q).min} = lowest</span>
            <span>{ratingScale(q).max} = highest</span>
          </p>
          {!q.is_required && value.value !== null && (
            <button
              type="button"
              className="mt-2 text-sm text-leaf-300 underline"
              onClick={() => onChange({ kind: "rating", value: null })}
            >
              Clear rating
            </button>
          )}
        </div>
      )}

      {(q.question_type === "SHORT_TEXT" || q.question_type === "LONG_TEXT") && value.kind === "text" && (
        <TextAnswer
          q={q}
          value={value.value}
          invalid={invalid}
          onChange={(v) => onChange({ kind: "text", value: v })}
        />
      )}

      {errors.length > 0 && (
        <div
          id={errorId}
          role="alert"
          className="rounded-lg bg-red-500/15 px-3 py-2 text-sm text-red-100 ring-1 ring-red-300/40"
        >
          {errors.map((e) => (
            <p key={e}>
              <span aria-hidden>⚠ </span>
              {e}
            </p>
          ))}
        </div>
      )}
    </fieldset>
  );
}

function TextAnswer({
  q,
  value,
  onChange,
  invalid,
}: {
  q: QuestionRead;
  value: string;
  onChange: (v: string) => void;
  invalid: boolean;
}) {
  const id = useId();
  const max = textMaxLength(q);
  const length = [...value.trim()].length;
  const common = {
    id,
    value,
    "aria-invalid": invalid || undefined,
    "aria-describedby": `${id}-count`,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onChange(e.target.value),
    className:
      "block w-full rounded-xl border border-white/20 bg-forest-950/50 px-4 py-3 text-base text-white placeholder:text-white/45 focus:border-leaf-400 focus:outline-none focus:ring-2 focus:ring-leaf-400/40",
  };
  return (
    <div>
      <label htmlFor={id} className="sr-only">
        Your answer
      </label>
      {q.question_type === "SHORT_TEXT" ? (
        <input type="text" {...common} placeholder="Type your answer" autoComplete="off" />
      ) : (
        <textarea {...common} rows={6} placeholder="Type your answer" />
      )}
      <p
        id={`${id}-count`}
        className={cn("mt-1 text-right text-xs", length > max ? "text-red-200" : "text-white/60")}
      >
        {length} / {max} characters
      </p>
      <p className="mt-1 text-xs text-white/60">
        Avoid names, contact details or anything that could identify you or others.
      </p>
    </div>
  );
}
