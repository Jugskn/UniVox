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

/** Start a draft with a title; everything else is configured in the builder. */
export function CreateSurveyPage() {
  const { me } = useAuth();
  const navigate = useNavigate();
  const orgs = me?.creator_organizations ?? [];
  const [organization, setOrganization] = useState(orgs[0]?.id ?? "");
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
      <form
        className="panel max-w-2xl space-y-5 p-6"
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
    </>
  );
}
