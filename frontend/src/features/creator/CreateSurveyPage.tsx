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
    <>
      <PageHeader
        title="Create Survey"
        subtitle="Start a draft. You can add questions, a cover and audience settings before publishing."
      />
      <div className="panel max-w-2xl space-y-5 p-4 sm:p-6">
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
        <div role="group" aria-label="How do you want to start?" className="grid gap-3 sm:grid-cols-2">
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
                "rounded-xl border p-4 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-leaf-600",
                mode === value ? "border-leaf-600 bg-leaf-50" : "border-mist-200 bg-white hover:bg-mist-100",
              )}
            >
              <span className="block text-sm font-semibold text-ink-900">{label}</span>
              <span className="mt-0.5 block text-xs text-ink-600">{hint}</span>
            </button>
          ))}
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
          <form
            className="space-y-5"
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
                  rows={4}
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
        )}
      </div>
    </>
  );
}
