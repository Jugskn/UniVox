import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { creatorApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { cn } from "@/lib/format";
import { GenesPanel } from "./GenesPanel";

const NEXT_STEPS = [
  ["Add questions", "Choice, rating and written answers."],
  ["Set audience and results", "Who can answer, who sees results and when."],
  ["Add a cover", "Optional; a branded card is used otherwise."],
  ["Preview and publish", "Publish now or schedule an opening time."],
] as const;

/** Start a draft by hand, or have GENES draft one to review. Either way it lands in the builder. */
export function CreateSurveyPage() {
  const { me } = useAuth();
  const navigate = useNavigate();
  const orgs = me?.creator_organizations ?? [];
  const [picked, setOrganization] = useState("");
  const organization = picked || (orgs[0]?.id ?? "");
  const [mode, setMode] = useState<"scratch" | "genes">("scratch");
  // Once opened, GENES stays mounted (hidden), so switching to manual creation and back keeps
  // the brief, the generated draft and any cooldown.
  const [genesOpened, setGenesOpened] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({
    mutationFn: () =>
      creatorApi.create({ organization, title: title.trim(), description: description.trim() }),
    onSuccess: (s) => navigate(`/creator/surveys/${s.id}`, { replace: true, state: { created: true } }),
  });
  const fe = create.error instanceof ApiError ? create.error.fieldErrors : {};

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        title="Create Survey"
        subtitle="Start a draft. You can add questions, a cover and audience settings before publishing."
      />
      {/* Setup bar: who it is for and how to start, in one line on wide screens. */}
      <div className="panel mb-3 grid gap-3 p-3 sm:mb-4 lg:grid-cols-[minmax(0,23rem)_minmax(0,1fr)] lg:items-end lg:gap-4 xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <Field label="Organization" required error={fe.organization}>
          {({ id, describedBy, invalid }) => (
            <Select
              id={id}
              value={organization}
              onChange={(e) => setOrganization(e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            >
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div role="group" aria-label="How do you want to start?" className="grid grid-cols-2 gap-2 sm:gap-3">
          {(
            [
              ["scratch", "Start from scratch", "Name it and add your own questions."],
              [
                "genes",
                "Generate with GENES",
                "Describe your topic; AI drafts the questions for you to review.",
              ],
            ] as const
          ).map(([value, label, hint]) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => {
                setMode(value);
                if (value === "genes") setGenesOpened(true);
              }}
              className={cn(
                "flex min-h-11 flex-col justify-center rounded-xl border px-3 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-leaf-600",
                mode === value
                  ? "border-leaf-700 bg-emerald-50 ring-1 ring-leaf-700"
                  : "border-mist-200 bg-white hover:bg-mist-100",
              )}
            >
              <span className="block text-sm leading-tight font-semibold text-ink-900">{label}</span>
              <span className="mt-0.5 block text-xs text-ink-700 max-sm:sr-only lg:max-xl:sr-only">
                {hint}
              </span>
            </button>
          ))}
        </div>
      </div>
      {genesOpened && (
        <div hidden={mode !== "genes"}>
          <GenesPanel
            organization={organization}
            onAccepted={(s) =>
              navigate(`/creator/surveys/${s.id}`, {
                replace: true,
                state: { created: true, generated: true },
              })
            }
            onCreateManually={() => setMode("scratch")}
          />
        </div>
      )}
      {mode === "scratch" && (
        <div className="grid gap-3 sm:gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
          <form
            className="panel space-y-4 p-3 sm:p-5"
            noValidate
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (title.trim()) create.mutate();
            }}
          >
            {create.isError && !Object.keys(fe).length && (
              <Alert tone="error" live>
                {errorMessage(create.error)}
              </Alert>
            )}
            <Field
              label="Title"
              required
              error={fe.title ?? (create.isIdle || title.trim() ? undefined : "Enter a title.")}
              hint="Clear and neutral, up to 200 characters."
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  value={title}
                  maxLength={200}
                  onChange={(e) => setTitle(e.target.value)}
                  aria-describedby={describedBy}
                  invalid={invalid}
                />
              )}
            </Field>
            <Field
              label="Description"
              error={fe.description}
              hint="What the survey is about and how results will be used."
            >
              {({ id, describedBy, invalid }) => (
                <Textarea
                  id={id}
                  rows={5}
                  maxLength={2000}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  aria-describedby={describedBy}
                  invalid={invalid}
                />
              )}
            </Field>
            <div className="flex justify-end">
              <Button type="submit" loading={create.isPending} disabled={!title.trim() || !organization}>
                Create draft
              </Button>
            </div>
          </form>
          <aside aria-labelledby="next-steps" className="panel hidden p-5 text-sm text-ink-700 lg:block">
            <h2 id="next-steps" className="font-semibold text-ink-900">
              After you create the draft
            </h2>
            <ol className="mt-3 space-y-3">
              {NEXT_STEPS.map(([step, detail], i) => (
                <li key={step} className="flex gap-3">
                  <span
                    aria-hidden
                    className="flex size-6 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-xs font-semibold text-leaf-800"
                  >
                    {i + 1}
                  </span>
                  <span>
                    <span className="block font-medium text-ink-900">{step}</span>
                    <span className="text-xs text-ink-500">{detail}</span>
                  </span>
                </li>
              ))}
            </ol>
          </aside>
        </div>
      )}
    </div>
  );
}
