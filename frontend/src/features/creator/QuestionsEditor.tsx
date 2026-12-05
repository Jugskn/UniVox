/**
 * Question editor for drafts (D-024). Each question saves on its own; options are sent as
 * a whole list (ids keep existing options). Reordering uses Move up/down buttons, which
 * work from the keyboard, and the reorder endpoint with every id exactly once.
 * Published surveys show the questions read-only.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";

import { creatorApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type { CreatorQuestion, QuestionType } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert } from "@/components/ui/Feedback";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/Form";
import { QUESTION_TYPE_LABEL } from "@/lib/format";

const TYPES: QuestionType[] = ["SINGLE_CHOICE", "MULTIPLE_CHOICE", "RATING", "SHORT_TEXT", "LONG_TEXT"];
const isChoice = (t: string) => t === "SINGLE_CHOICE" || t === "MULTIPLE_CHOICE";
const isText = (t: string) => t === "SHORT_TEXT" || t === "LONG_TEXT";

interface Draft {
  prompt: string;
  help_text: string;
  question_type: QuestionType;
  is_required: boolean;
  min_selections: string;
  max_selections: string;
  text_max_length: string;
  options: { id?: string; label: string; key: string }[];
}

let keySeq = 0;
const newKey = () => `o${++keySeq}`;

function toDraft(q?: CreatorQuestion): Draft {
  return {
    prompt: q?.prompt ?? "",
    help_text: q?.help_text ?? "",
    question_type: (q?.question_type as QuestionType) ?? "SINGLE_CHOICE",
    is_required: q?.is_required ?? true,
    min_selections: q?.min_selections != null ? String(q.min_selections) : "",
    max_selections: q?.max_selections != null ? String(q.max_selections) : "",
    text_max_length: q?.text_max_length != null ? String(q.text_max_length) : "",
    options: q
      ? (q.options ?? []).map((o) => ({ id: o.id, label: o.label, key: o.id ?? newKey() }))
      : [
          { label: "", key: newKey() },
          { label: "", key: newKey() },
        ],
  };
}

export function toQuestionPayload(d: Draft): Partial<CreatorQuestion> {
  const body: Record<string, unknown> = {
    prompt: d.prompt.trim(),
    help_text: d.help_text.trim(),
    question_type: d.question_type,
    is_required: d.is_required,
  };
  if (isChoice(d.question_type)) {
    body.options = d.options
      .filter((o) => o.label.trim())
      .map((o) => (o.id ? { id: o.id, label: o.label.trim() } : { label: o.label.trim() }));
  }
  if (d.question_type === "MULTIPLE_CHOICE") {
    body.min_selections = d.min_selections ? Number(d.min_selections) : null;
    body.max_selections = d.max_selections ? Number(d.max_selections) : null;
  }
  if (isText(d.question_type)) body.text_max_length = d.text_max_length ? Number(d.text_max_length) : null;
  return body as Partial<CreatorQuestion>;
}

function QuestionForm({
  surveyId,
  question,
  onDone,
  onCancel,
}: {
  surveyId: string;
  question?: CreatorQuestion;
  onDone: () => void;
  onCancel: () => void;
}) {
  const queryClient = useQueryClient();
  const [d, setD] = useState<Draft>(() => toDraft(question));
  const save = useMutation({
    mutationFn: () =>
      question
        ? creatorApi.updateQuestion(surveyId, question.id, toQuestionPayload(d))
        : creatorApi.addQuestion(surveyId, toQuestionPayload(d)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["creator-questions", surveyId] });
      void queryClient.invalidateQueries({ queryKey: ["creator-readiness", surveyId] });
      onDone();
    },
  });
  const fe = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((p) => ({ ...p, [k]: v }));
  const moveOption = (i: number, delta: number) =>
    setD((p) => {
      const opts = [...p.options];
      const j = i + delta;
      if (j < 0 || j >= opts.length) return p;
      [opts[i], opts[j]] = [opts[j]!, opts[i]!];
      return { ...p, options: opts };
    });
  const maxLimit = d.question_type === "SHORT_TEXT" ? 500 : 5000;

  return (
    <form
      className="space-y-4 rounded-xl border border-leaf-600/40 bg-emerald-50/30 p-3 sm:p-4"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="Question" required error={fe.prompt} hint="Ask one thing at a time, in neutral wording.">
        {({ id, describedBy, invalid }) => (
          <Textarea
            id={id}
            rows={3}
            maxLength={500}
            value={d.prompt}
            onChange={(e) => set("prompt", e.target.value)}
            aria-describedby={describedBy}
            invalid={invalid}
          />
        )}
      </Field>
      <Field label="Help text" error={fe.help_text}>
        {({ id, describedBy, invalid }) => (
          <Input
            id={id}
            maxLength={500}
            value={d.help_text}
            onChange={(e) => set("help_text", e.target.value)}
            aria-describedby={describedBy}
            invalid={invalid}
          />
        )}
      </Field>
      <div className="flex flex-wrap items-end gap-6">
        <Field label="Type" error={fe.question_type} className="min-w-52">
          {({ id, describedBy }) => (
            <Select
              id={id}
              value={d.question_type}
              onChange={(e) => set("question_type", e.target.value as QuestionType)}
              aria-describedby={describedBy}
            >
              {TYPES.map((t) => (
                <option key={t} value={t}>
                  {QUESTION_TYPE_LABEL[t]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Checkbox
          label="Required"
          checked={d.is_required}
          onChange={(e) => set("is_required", e.target.checked)}
          className="pb-3"
        />
      </div>
      {question && question.question_type !== d.question_type && (
        <Alert tone="warning">
          Changing the type resets its type-specific settings
          {isChoice(question.question_type) && !isChoice(d.question_type) ? " and deletes its options" : ""}.
        </Alert>
      )}

      {isChoice(d.question_type) && (
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">
            Options <span className="font-normal text-ink-500">(2–20, unique)</span>
          </legend>
          {d.options.map((o, i) => (
            <div key={o.key} className="flex flex-wrap items-center justify-end gap-x-1 sm:gap-x-2">
              <label className="sr-only" htmlFor={`opt-${o.key}`}>
                Option {i + 1}
              </label>
              <Input
                id={`opt-${o.key}`}
                value={o.label}
                maxLength={200}
                placeholder={`Option ${i + 1}`}
                className="min-w-0 flex-1 basis-56"
                onChange={(e) =>
                  set(
                    "options",
                    d.options.map((x) => (x.key === o.key ? { ...x, label: e.target.value } : x)),
                  )
                }
              />
              <div className="ml-auto flex">
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => moveOption(i, -1)}
                  disabled={i === 0}
                  aria-label={`Move option ${i + 1} up`}
                >
                  <ArrowUp aria-hidden className="size-4" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => moveOption(i, 1)}
                  disabled={i === d.options.length - 1}
                  aria-label={`Move option ${i + 1} down`}
                >
                  <ArrowDown aria-hidden className="size-4" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    set(
                      "options",
                      d.options.filter((x) => x.key !== o.key),
                    )
                  }
                  aria-label={`Remove option ${i + 1}`}
                >
                  <X aria-hidden className="size-4" />
                </Button>
              </div>
            </div>
          ))}
          {fe.options && <p className="text-xs text-red-700">{fe.options.join(" ")}</p>}
          <Button
            size="sm"
            variant="secondary"
            disabled={d.options.length >= 20}
            onClick={() => set("options", [...d.options, { label: "", key: newKey() }])}
            icon={<Plus aria-hidden className="size-4" />}
          >
            Add option
          </Button>
        </fieldset>
      )}
      {d.question_type === "MULTIPLE_CHOICE" && (
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Minimum selections" hint="Default 1." error={fe.min_selections}>
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                type="number"
                min={1}
                max={20}
                value={d.min_selections}
                onChange={(e) => set("min_selections", e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
          <Field label="Maximum selections" hint="Default: all options." error={fe.max_selections}>
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                type="number"
                min={1}
                max={20}
                value={d.max_selections}
                onChange={(e) => set("max_selections", e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
        </div>
      )}
      {d.question_type === "RATING" && (
        <p className="text-sm text-ink-500">Respondents choose a whole number from 1 to 5.</p>
      )}
      {isText(d.question_type) && (
        <Field
          label="Maximum length (characters)"
          hint={`1–${maxLimit}; default ${d.question_type === "SHORT_TEXT" ? 200 : 2000}.`}
          error={fe.text_max_length}
        >
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              type="number"
              min={1}
              max={maxLimit}
              value={d.text_max_length}
              onChange={(e) => set("text_max_length", e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
              className="max-w-40"
            />
          )}
        </Field>
      )}
      {save.isError && (
        <Alert tone="error" live>
          {Object.keys(fe).length ? "Please fix the highlighted fields." : errorMessage(save.error)}
        </Alert>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" onClick={onCancel} disabled={save.isPending}>
          Cancel
        </Button>
        <Button type="submit" loading={save.isPending} disabled={!d.prompt.trim()}>
          {question ? "Save question" : "Add question"}
        </Button>
      </div>
    </form>
  );
}

export function QuestionsEditor({
  surveyId,
  questions,
  editable,
}: {
  surveyId: string;
  questions: CreatorQuestion[];
  editable: boolean;
}) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<CreatorQuestion | null>(null);
  const [announce, setAnnounce] = useState("");
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["creator-questions", surveyId] });
    void queryClient.invalidateQueries({ queryKey: ["creator-readiness", surveyId] });
  };
  const reorder = useMutation({
    mutationFn: (ids: string[]) => creatorApi.reorder(surveyId, ids),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: (q: CreatorQuestion) => creatorApi.deleteQuestion(surveyId, q.id),
    onSuccess: () => {
      setConfirmDelete(null);
      invalidate();
    },
  });

  function move(index: number, delta: number) {
    const ids = questions.map((q) => q.id);
    const j = index + delta;
    if (j < 0 || j >= ids.length) return;
    [ids[index], ids[j]] = [ids[j]!, ids[index]!];
    setAnnounce(`Question moved to position ${j + 1} of ${ids.length}.`);
    reorder.mutate(ids);
  }

  return (
    <div className="space-y-3">
      <p className="sr-only" aria-live="polite">
        {announce}
      </p>
      {!editable && <Alert tone="info">Questions are locked because the survey is published.</Alert>}
      {questions.length === 0 && editing !== "new" && (
        <p className="text-sm text-ink-500">No questions yet. Add at least one before publishing.</p>
      )}
      <ol className="space-y-3">
        {questions.map((q, i) => (
          <li key={q.id}>
            {editing === q.id ? (
              <QuestionForm
                surveyId={surveyId}
                question={q}
                onDone={() => setEditing(null)}
                onCancel={() => setEditing(null)}
              />
            ) : (
              <div className="flex flex-col gap-2 rounded-xl border border-mist-200 bg-white p-3 sm:flex-row sm:items-start sm:justify-between sm:gap-3 sm:p-4">
                <div className="min-w-0 flex-1 wrap-anywhere">
                  <p className="text-xs text-ink-500">
                    {i + 1}. {QUESTION_TYPE_LABEL[q.question_type]} ·{" "}
                    {q.is_required ? "Required" : "Optional"}
                  </p>
                  <p className="mt-1 font-medium">{q.prompt}</p>
                  {isChoice(q.question_type) && (
                    <ul aria-label="Options" className="mt-2 flex flex-wrap gap-1.5">
                      {(q.options ?? []).map((o) => (
                        <li
                          key={o.id ?? o.label}
                          className="max-w-full rounded-lg bg-mist-100 px-2.5 py-0.5 text-xs font-medium text-ink-700"
                        >
                          {o.label}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                {editable && (
                  <div className="flex flex-wrap items-center justify-end gap-1 sm:shrink-0">
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => move(i, -1)}
                      disabled={i === 0 || reorder.isPending}
                      aria-label={`Move question ${i + 1} up`}
                    >
                      <ArrowUp aria-hidden className="size-4" />
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => move(i, 1)}
                      disabled={i === questions.length - 1 || reorder.isPending}
                      aria-label={`Move question ${i + 1} down`}
                    >
                      <ArrowDown aria-hidden className="size-4" />
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => setEditing(q.id)}>
                      Edit<span className="sr-only"> question {i + 1}</span>
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setConfirmDelete(q)}
                      aria-label={`Delete question ${i + 1}`}
                    >
                      <Trash2 aria-hidden className="size-4 text-red-700" />
                    </Button>
                  </div>
                )}
              </div>
            )}
          </li>
        ))}
      </ol>
      {reorder.isError && (
        <Alert tone="error" live>
          {errorMessage(reorder.error)}
        </Alert>
      )}
      {editable && editing === "new" && (
        <QuestionForm surveyId={surveyId} onDone={() => setEditing(null)} onCancel={() => setEditing(null)} />
      )}
      {editable && editing !== "new" && (
        <Button
          variant="secondary"
          onClick={() => setEditing("new")}
          disabled={questions.length >= 50}
          icon={<Plus aria-hidden className="size-4" />}
        >
          Add question
        </Button>
      )}
      <Dialog
        open={confirmDelete !== null}
        onClose={() => setConfirmDelete(null)}
        busy={remove.isPending}
        title="Delete this question?"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmDelete(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={() => confirmDelete && remove.mutate(confirmDelete)}
            >
              Delete
            </Button>
          </>
        }
      >
        <p className="text-sm">
          “{confirmDelete?.prompt}” and its options will be deleted. The other questions are renumbered.
        </p>
        {remove.isError && (
          <Alert tone="error" className="mt-3" live>
            {errorMessage(remove.error)}
          </Alert>
        )}
      </Dialog>
    </div>
  );
}
