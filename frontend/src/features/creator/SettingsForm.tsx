/**
 * Survey settings. Drafts can change everything; after publication only the fields the
 * API lists in `editable_fields` are enabled (description, alt text, end time while open).
 * Only changed fields are sent.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import { collegesApi, creatorApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type { CreatorSurvey } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Feedback";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/Form";
import { AUDIENCE_LABEL, TIMING_DESCRIPTION, TIMING_LABEL, cn } from "@/lib/format";

type Values = {
  title: string;
  description: string;
  language: string;
  starts_at: string;
  ends_at: string;
  open_to_students: boolean;
  open_to_faculty: boolean;
  eligible_colleges: string[];
  eligible_year_levels: number[];
  discoverability: string;
  results_timing: string;
  results_audience: string;
  allow_response_revision: boolean;
  text_response_visibility: string;
  cover_alt_text: string;
};

/** ISO → value for <input type="datetime-local"> in the browser's time zone. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

function fromSurvey(s: CreatorSurvey): Values {
  return {
    title: s.title,
    description: s.description ?? "",
    language: s.language ?? "en",
    starts_at: toLocalInput(s.starts_at),
    ends_at: toLocalInput(s.ends_at),
    open_to_students: s.open_to_students ?? true,
    open_to_faculty: s.open_to_faculty ?? true,
    eligible_colleges: [...(s.eligible_colleges ?? [])],
    eligible_year_levels: [...(s.eligible_year_levels ?? [])],
    discoverability: s.discoverability ?? "PUBLIC",
    results_timing: s.results_timing ?? "AFTER_CLOSING",
    results_audience: s.results_audience ?? "ELIGIBLE_MEMBERS",
    allow_response_revision: s.allow_response_revision ?? false,
    text_response_visibility: s.text_response_visibility ?? "PRIVATE",
    cover_alt_text: s.cover_alt_text ?? "",
  };
}

function toPayload(v: Values): Partial<CreatorSurvey> {
  return {
    ...v,
    starts_at: fromLocalInput(v.starts_at),
    ends_at: fromLocalInput(v.ends_at),
  } as unknown as Partial<CreatorSurvey>;
}

function Radios({
  name,
  value,
  onChange,
  options,
  disabled,
  legend,
}: {
  name: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string; hint?: string }[];
  disabled: boolean;
  legend: string;
}) {
  return (
    <fieldset className="space-y-2" disabled={disabled}>
      <legend className="mb-1 text-sm font-medium text-ink-900">{legend}</legend>
      {options.map((o) => (
        <label
          key={o.value}
          className={cn(
            "flex cursor-pointer gap-3 rounded-xl border p-3 text-sm",
            value === o.value ? "border-leaf-600 bg-emerald-50/60" : "border-mist-200",
            disabled && "cursor-not-allowed opacity-70",
          )}
        >
          <input
            type="radio"
            name={name}
            value={o.value}
            checked={value === o.value}
            onChange={() => onChange(o.value)}
            className="mt-0.5 accent-leaf-700"
          />
          <span>
            <span className="font-medium">{o.label}</span>
            {o.hint && <span className="block text-xs text-ink-500">{o.hint}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

function Section({ title, children, locked }: { title: string; children: ReactNode; locked?: boolean }) {
  return (
    <section className="space-y-3 border-t border-mist-200 pt-4 first:border-0 first:pt-0 xl:grid xl:grid-cols-[11rem_minmax(0,1fr)] xl:gap-6 xl:space-y-0 sm:pt-5">
      <h3 className="flex flex-wrap items-center gap-2 self-start font-semibold">
        {title}
        {locked && (
          <span className="inline-flex items-center gap-1 text-xs font-normal text-ink-500">
            <Lock aria-hidden className="size-3.5" /> locked after publication
          </span>
        )}
      </h3>
      <div className="min-w-0 space-y-4">{children}</div>
    </section>
  );
}

export function SettingsForm({ survey }: { survey: CreatorSurvey }) {
  const queryClient = useQueryClient();
  const initial = useMemo(() => fromSurvey(survey), [survey]);
  const [values, setValues] = useState<Values>(initial);
  const [saved, setSaved] = useState(false);
  const editable = new Set(survey.editable_fields ?? []);
  const isDraft = survey.status === "DRAFT";
  const can = (f: keyof Values) => editable.has(f);
  const colleges = useQuery({
    queryKey: ["creator-colleges"],
    queryFn: collegesApi.list,
    staleTime: 5 * 60_000,
    enabled: isDraft,
  });

  const save = useMutation({
    mutationFn: () => {
      const now = toPayload(values) as Record<string, unknown>;
      const before = toPayload(initial) as Record<string, unknown>;
      const changed: Record<string, unknown> = {};
      for (const key of Object.keys(now)) {
        if (!editable.has(key)) continue;
        if (JSON.stringify(now[key]) !== JSON.stringify(before[key])) changed[key] = now[key];
      }
      return creatorApi.update(survey.id, changed as Partial<CreatorSurvey>);
    },
    onSuccess: (updated) => {
      setValues(fromSurvey(updated));
      queryClient.setQueryData(["creator-survey", survey.id], updated);
      void queryClient.invalidateQueries({ queryKey: ["creator-readiness", survey.id] });
      setSaved(true);
    },
  });
  const fe = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const set = <K extends keyof Values>(k: K, v: Values[K]) => {
    setSaved(false);
    setValues((prev) => ({ ...prev, [k]: v }));
  };
  const dirty = JSON.stringify(values) !== JSON.stringify(initial);
  const knownColleges = useMemo(() => {
    const list = colleges.data ?? [];
    const extra = values.eligible_colleges
      .filter((c) => !list.some((x) => x.code === c))
      .map((code) => ({ code, name: "(inactive college)" }));
    return [...list, ...extra];
  }, [colleges.data, values.eligible_colleges]);

  if (survey.status === "REMOVED")
    return <Alert tone="warning">This survey was removed by an administrator. Nothing can be edited.</Alert>;

  return (
    <form
      className="space-y-6"
      noValidate
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        setSaved(false);
        save.mutate();
      }}
    >
      {!isDraft && (
        <Alert tone="info">
          This survey is published. To keep the promises made to respondents, only the description, cover alt
          text
          {survey.status !== "CLOSED" ? " and the closing time" : ""} can change. Every change is audited.
        </Alert>
      )}

      <Section title="Basics">
        <Field label="Title" required error={fe.title}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={values.title}
              maxLength={200}
              disabled={!can("title")}
              onChange={(e) => set("title", e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <Field label="Description" error={fe.description}>
          {({ id, describedBy, invalid }) => (
            <Textarea
              id={id}
              rows={4}
              maxLength={2000}
              value={values.description}
              disabled={!can("description")}
              onChange={(e) => set("description", e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Language" error={fe.language}>
            {({ id, describedBy, invalid }) => (
              <Select
                id={id}
                value={values.language}
                disabled={!can("language")}
                onChange={(e) => set("language", e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              >
                <option value="en">English</option>
                <option value="fil">Filipino</option>
                <option value="ceb">Cebuano</option>
              </Select>
            )}
          </Field>
          <Field label="Opens" hint="Leave empty to open when you publish." error={fe.starts_at}>
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                type="datetime-local"
                value={values.starts_at}
                disabled={!can("starts_at")}
                onChange={(e) => set("starts_at", e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
          <Field label="Closes" hint="Optional. You can also close manually." error={fe.ends_at}>
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                type="datetime-local"
                value={values.ends_at}
                disabled={!can("ends_at")}
                onChange={(e) => set("ends_at", e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
        </div>
      </Section>

      <Section title="Who can answer" locked={!isDraft}>
        <fieldset className="flex flex-wrap gap-6" disabled={!can("open_to_students")}>
          <legend className="sr-only">Member types</legend>
          <Checkbox
            label="Students"
            checked={values.open_to_students}
            onChange={(e) => set("open_to_students", e.target.checked)}
          />
          <Checkbox
            label="Faculty"
            checked={values.open_to_faculty}
            onChange={(e) => set("open_to_faculty", e.target.checked)}
          />
        </fieldset>
        {fe.open_to_students && <p className="text-xs text-red-700">{fe.open_to_students.join(" ")}</p>}
        <fieldset disabled={!can("eligible_colleges")}>
          <legend className="text-sm font-medium">
            Colleges <span className="font-normal text-ink-500">(none selected = every college)</span>
          </legend>
          {isDraft && colleges.isError && (
            <p className="mt-1 text-xs text-red-700">
              Could not load colleges: {errorMessage(colleges.error)}
            </p>
          )}
          <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {knownColleges.map((c) => (
              <Checkbox
                key={c.code}
                label={`${c.code} — ${c.name}`}
                checked={values.eligible_colleges.includes(c.code)}
                onChange={(e) =>
                  set(
                    "eligible_colleges",
                    e.target.checked
                      ? [...values.eligible_colleges, c.code]
                      : values.eligible_colleges.filter((x) => x !== c.code),
                  )
                }
              />
            ))}
          </div>
          {fe.eligible_colleges && (
            <p className="mt-1 text-xs text-red-700">{fe.eligible_colleges.join(" ")}</p>
          )}
        </fieldset>
        <fieldset disabled={!can("eligible_year_levels") || !values.open_to_students}>
          <legend className="text-sm font-medium">
            Student year levels{" "}
            <span className="font-normal text-ink-500">(none = all; faculty are never limited by year)</span>
          </legend>
          <div className="mt-2 grid grid-cols-3 gap-3 sm:flex sm:flex-wrap sm:gap-4">
            {[1, 2, 3, 4, 5, 6].map((y) => (
              <Checkbox
                key={y}
                label={`Year ${y}`}
                checked={values.eligible_year_levels.includes(y)}
                onChange={(e) =>
                  set(
                    "eligible_year_levels",
                    e.target.checked
                      ? [...values.eligible_year_levels, y].sort()
                      : values.eligible_year_levels.filter((x) => x !== y),
                  )
                }
              />
            ))}
          </div>
        </fieldset>
        <Radios
          legend="Who can discover it"
          name="discoverability"
          value={values.discoverability}
          onChange={(v) => set("discoverability", v)}
          disabled={!can("discoverability")}
          options={[
            {
              value: "PUBLIC",
              label: "Everyone, including visitors",
              hint: "Ineligible people can see it but cannot answer.",
            },
            {
              value: "ELIGIBLE_ONLY",
              label: "Only eligible signed-in members",
              hint: "Hidden from everyone else.",
            },
          ]}
        />
      </Section>

      <Section title="Results" locked={!isDraft}>
        <div className="grid gap-5 lg:grid-cols-2">
          <Radios
            legend="When results are released"
            name="results_timing"
            value={values.results_timing}
            onChange={(v) => set("results_timing", v)}
            disabled={!can("results_timing")}
            options={["LIVE", "AFTER_PARTICIPATION", "AFTER_CLOSING"].map((t) => ({
              value: t,
              label: TIMING_LABEL[t]!,
              hint: TIMING_DESCRIPTION[t],
            }))}
          />
          <Radios
            legend="Who can see results"
            name="results_audience"
            value={values.results_audience}
            onChange={(v) => set("results_audience", v)}
            disabled={!can("results_audience")}
            options={["EVERYONE", "ELIGIBLE_MEMBERS", "CREATORS_AND_ADMINS"].map((a) => ({
              value: a,
              label: AUDIENCE_LABEL[a]!,
            }))}
          />
        </div>
        <Radios
          legend="Written answers"
          name="text_response_visibility"
          value={values.text_response_visibility}
          onChange={(v) => set("text_response_visibility", v)}
          disabled={!can("text_response_visibility")}
          options={[
            {
              value: "PRIVATE",
              label: "Private to your organization",
              hint: "You read them with identifiers removed, once a question has at least five answers.",
            },
            {
              value: "PUBLIC_AFTER_MODERATION",
              label: "Public after moderation",
              hint: "Administrators approve de-identified copies before anyone else sees them.",
            },
          ]}
        />
        <Checkbox
          label="Allow respondents to revise their answers while the survey is open"
          hint="A revision replaces the previous answers; the person is still counted once."
          checked={values.allow_response_revision}
          disabled={!can("allow_response_revision")}
          onChange={(e) => set("allow_response_revision", e.target.checked)}
        />
        <p className="text-xs text-ink-500">
          Results are always withheld until at least five people respond, for every audience including you.
        </p>
      </Section>

      {save.isError && !Object.keys(fe).length && (
        <Alert tone="error" live>
          {errorMessage(save.error)}
        </Alert>
      )}
      {save.isError && Object.keys(fe).length > 0 && (
        <Alert tone="error" live>
          Some settings need attention: {Object.values(fe).flat().join(" ")}
        </Alert>
      )}
      {saved && !dirty && (
        <p role="status" className="text-sm text-emerald-700">
          Settings saved.
        </p>
      )}
      <div
        className={cn(
          "-mx-3 -mb-3 flex justify-end gap-2 rounded-b-2xl border-t border-mist-200 bg-white px-3 py-2.5 sm:-mx-5 sm:-mb-5 sm:gap-3 sm:px-5 sm:py-3",
          // The bar follows the reader only while there is something to save.
          dirty && "sticky bottom-0 z-10 pb-[max(0.625rem,env(safe-area-inset-bottom))]",
        )}
      >
        <Button
          type="button"
          variant="ghost"
          disabled={!dirty || save.isPending}
          onClick={() => setValues(initial)}
        >
          Discard changes
        </Button>
        <Button type="submit" loading={save.isPending} disabled={!dirty || editable.size === 0}>
          Save settings
        </Button>
      </div>
    </form>
  );
}
