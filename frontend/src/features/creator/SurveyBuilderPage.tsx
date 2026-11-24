import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  CalendarX2,
  CheckCircle2,
  Eye,
  ImagePlus,
  Lock,
  Rocket,
  Trash2,
} from "lucide-react";
import { useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";

import { asList, creatorApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type { CreatorSurvey, PreviewDocument, Readiness } from "@/api/types";
import { PageHeader } from "@/components/layout/DashboardShell";
import { StatusBadge } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, ErrorState, PageLoader, Spinner } from "@/components/ui/Feedback";
import { Field, Input } from "@/components/ui/Form";
import { SurveyCover } from "@/features/discovery/SurveyCover";
import { AUDIENCE_LABEL, QUESTION_TYPE_LABEL, TIMING_LABEL, cn, formatDateTime } from "@/lib/format";
import { QuestionsEditor } from "./QuestionsEditor";
import { SettingsForm } from "./SettingsForm";

const COVER_TYPES = ["image/jpeg", "image/png", "image/webp"];
const COVER_MAX_BYTES = 1.5 * 1024 * 1024;

type Tab = "questions" | "settings" | "cover";

export function SurveyBuilderPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("questions");
  const [now] = useState(() => Date.now());
  const [dialog, setDialog] = useState<null | "publish" | "close" | "unschedule" | "delete" | "preview">(
    null,
  );

  const survey = useQuery({
    queryKey: ["creator-survey", id],
    queryFn: () => creatorApi.get(id),
    retry: false,
  });
  const questions = useQuery({
    queryKey: ["creator-questions", id],
    queryFn: () => creatorApi.questions(id),
    enabled: survey.isSuccess,
  });
  const readiness = useQuery({
    queryKey: ["creator-readiness", id],
    queryFn: () => creatorApi.readiness(id),
    enabled: survey.isSuccess && survey.data.status === "DRAFT",
  });

  const refreshAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["creator-survey", id] });
    void queryClient.invalidateQueries({ queryKey: ["creator-readiness", id] });
    void queryClient.invalidateQueries({ queryKey: ["creator-surveys"] });
    void queryClient.invalidateQueries({ queryKey: ["creator-count"] });
  };
  const transition = useMutation({
    mutationFn: (kind: "publish" | "close" | "unschedule" | "delete") =>
      kind === "publish"
        ? creatorApi.publish(id)
        : kind === "close"
          ? creatorApi.close(id)
          : kind === "unschedule"
            ? creatorApi.unschedule(id)
            : creatorApi.remove(id).then(() => null),
    onSuccess: (result, kind) => {
      setDialog(null);
      if (kind === "delete") {
        void queryClient.invalidateQueries({ queryKey: ["creator-surveys"] });
        navigate("/creator/surveys", { replace: true });
        return;
      }
      if (result) queryClient.setQueryData(["creator-survey", id], result);
      refreshAll();
    },
  });

  if (survey.isPending) return <PageLoader label="Loading survey" />;
  if (survey.isError)
    return survey.error instanceof ApiError && survey.error.status === 404 ? (
      <Alert tone="warning" title="Survey not found">
        It does not exist or belongs to an organization you do not represent.
      </Alert>
    ) : (
      <ErrorState error={survey.error} onRetry={() => survey.refetch()} />
    );

  const s = survey.data;
  const status = (s.effective_status as CreatorSurvey["status"]) ?? s.status;
  const qs = asList(questions.data).sort((a, b) => a.position - b.position);
  const isDraft = s.status === "DRAFT";
  const willSchedule = Boolean(s.starts_at && new Date(s.starts_at).getTime() > now);
  const issueCount = readiness.data?.issues.length ?? 0;

  return (
    <>
      <Link
        to="/creator/surveys"
        className="mb-3 inline-flex items-center gap-1 text-sm text-ink-500 hover:text-ink-900"
      >
        <ArrowLeft aria-hidden className="size-4" /> My Surveys
      </Link>
      <PageHeader
        title={s.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={status} /> {s.organization_detail.name}
            {s.published_at && <span>· published {formatDateTime(s.published_at)}</span>}
          </span>
        }
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setDialog("preview")}
              icon={<Eye aria-hidden className="size-4" />}
            >
              Preview
            </Button>
            {isDraft && (
              <>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setDialog("delete")}
                  icon={<Trash2 aria-hidden className="size-4" />}
                >
                  Delete draft
                </Button>
                <Button
                  size="sm"
                  onClick={() => setDialog("publish")}
                  icon={<Rocket aria-hidden className="size-4" />}
                >
                  {willSchedule ? "Schedule" : "Publish"}
                </Button>
              </>
            )}
            {status === "SCHEDULED" && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setDialog("unschedule")}
                icon={<CalendarX2 aria-hidden className="size-4" />}
              >
                Unschedule
              </Button>
            )}
            {status === "ACTIVE" && (
              <Button
                variant="danger"
                size="sm"
                onClick={() => setDialog("close")}
                icon={<Lock aria-hidden className="size-4" />}
              >
                Close survey
              </Button>
            )}
            {(status === "ACTIVE" || status === "CLOSED") && (
              <ButtonLink
                to={`/creator/surveys/${s.id}/results`}
                size="sm"
                variant="secondary"
                icon={<BarChart3 aria-hidden className="size-4" />}
              >
                Results
              </ButtonLink>
            )}
          </div>
        }
      />

      {(location.state as { created?: boolean } | null)?.created && (
        <Alert tone="success" className="mb-4">
          Draft created. Add questions, then publish when it is ready.
        </Alert>
      )}
      {s.removal && (
        <Alert tone="error" className="mb-4" title="Removed by an administrator">
          This survey no longer accepts responses and cannot be edited.
        </Alert>
      )}
      {transition.isError && (
        <Alert tone="error" className="mb-4" live title="That did not work">
          {errorMessage(transition.error)}
          {transition.error instanceof ApiError && Array.isArray(transition.error.details.issues) && (
            <ul className="mt-1 list-disc pl-5">
              {(transition.error.details.issues as { message?: string; code?: string }[]).map((i, n) => (
                <li key={n}>{i.message ?? i.code}</li>
              ))}
            </ul>
          )}
        </Alert>
      )}

      {isDraft && readiness.data && <ReadinessSummary readiness={readiness.data} />}

      <div
        role="tablist"
        aria-label="Survey builder"
        className="mb-4 flex gap-1 overflow-x-auto border-b border-mist-200"
      >
        {(
          [
            ["questions", `Questions (${qs.length})`],
            ["settings", "Settings and audience"],
            ["cover", "Cover image"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            role="tab"
            type="button"
            id={`tab-${key}`}
            aria-controls={`panel-${key}`}
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap",
              tab === key
                ? "border-leaf-600 text-ink-900"
                : "border-transparent text-ink-500 hover:text-ink-900",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="panel p-5" role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "questions" &&
          (questions.isPending ? (
            <Spinner />
          ) : questions.isError ? (
            <ErrorState error={questions.error} onRetry={() => questions.refetch()} />
          ) : (
            <QuestionsEditor surveyId={s.id} questions={qs} editable={isDraft} />
          ))}
        {tab === "settings" && <SettingsForm key={s.id} survey={s} />}
        {tab === "cover" && <CoverSection survey={s} />}
      </div>

      <Dialog
        open={dialog === "publish"}
        onClose={() => setDialog(null)}
        busy={transition.isPending}
        title={willSchedule ? "Schedule this survey?" : "Publish this survey now?"}
        description="After publication the questions, eligibility and results settings are locked to keep the promises made to respondents."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDialog(null)}>
              Keep editing
            </Button>
            <Button
              loading={transition.isPending}
              disabled={issueCount > 0}
              onClick={() => transition.mutate("publish")}
            >
              {willSchedule ? "Schedule" : "Publish now"}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm">
          {readiness.data && <ReadinessSummary readiness={readiness.data} compact />}
          <dl className="grid gap-2 sm:grid-cols-2">
            <div>
              <dt className="text-ink-500">Opens</dt>
              <dd>{willSchedule ? formatDateTime(s.starts_at) : "Immediately"}</dd>
            </div>
            <div>
              <dt className="text-ink-500">Closes</dt>
              <dd>{s.ends_at ? formatDateTime(s.ends_at) : "When you close it"}</dd>
            </div>
            <div>
              <dt className="text-ink-500">Who can answer</dt>
              <dd>{s.eligibility?.label}</dd>
            </div>
            <div>
              <dt className="text-ink-500">Results</dt>
              <dd>
                {TIMING_LABEL[s.results_timing ?? ""]} · {AUDIENCE_LABEL[s.results_audience ?? ""]}
              </dd>
            </div>
            <div>
              <dt className="text-ink-500">Revisions</dt>
              <dd>{s.allow_response_revision ? "Allowed while open" : "Not allowed"}</dd>
            </div>
            <div>
              <dt className="text-ink-500">Questions</dt>
              <dd>{qs.length}</dd>
            </div>
          </dl>
        </div>
      </Dialog>

      <ConfirmDialog
        open={dialog === "close"}
        onClose={() => setDialog(null)}
        busy={transition.isPending}
        title="Close this survey now?"
        confirm="Close survey"
        danger
        onConfirm={() => transition.mutate("close")}
      >
        It stops accepting responses immediately and its results are frozen as final. Closed surveys cannot be
        reopened.
      </ConfirmDialog>
      <ConfirmDialog
        open={dialog === "unschedule"}
        onClose={() => setDialog(null)}
        busy={transition.isPending}
        title="Return this survey to draft?"
        confirm="Unschedule"
        onConfirm={() => transition.mutate("unschedule")}
      >
        It will not open at the scheduled time. You can edit it and publish again.
      </ConfirmDialog>
      <ConfirmDialog
        open={dialog === "delete"}
        onClose={() => setDialog(null)}
        busy={transition.isPending}
        title="Delete this draft?"
        confirm="Delete draft"
        danger
        onConfirm={() => transition.mutate("delete")}
      >
        The draft, its questions and its cover are deleted permanently.
      </ConfirmDialog>
      {dialog === "preview" && <PreviewDialog surveyId={s.id} onClose={() => setDialog(null)} />}
    </>
  );
}

function ReadinessSummary({ readiness, compact }: { readiness: Readiness; compact?: boolean }) {
  if (readiness.ready && readiness.warnings.length === 0)
    return compact ? (
      <Alert tone="success">Ready to publish.</Alert>
    ) : (
      <div className="mb-4 flex items-center gap-2 text-sm text-emerald-800">
        <CheckCircle2 aria-hidden className="size-4" /> Ready to publish.
      </div>
    );
  return (
    <div className={cn("space-y-2", !compact && "mb-4")}>
      {readiness.issues.length > 0 && (
        <Alert tone="error" title="Fix these before publishing">
          <ul className="list-disc pl-5">
            {readiness.issues.map((i, n) => (
              <li key={n}>{i.message || i.code}</li>
            ))}
          </ul>
        </Alert>
      )}
      {readiness.warnings.length > 0 && (
        <Alert tone="warning" title="Worth checking (does not block publishing)">
          <ul className="list-disc pl-5">
            {readiness.warnings.map((i, n) => (
              <li key={n}>{i.message || i.code}</li>
            ))}
          </ul>
        </Alert>
      )}
    </div>
  );
}

function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  busy,
  title,
  confirm,
  danger,
  children,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  busy: boolean;
  title: string;
  confirm: string;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      busy={busy}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant={danger ? "danger" : "primary"} loading={busy} onClick={onConfirm}>
            {confirm}
          </Button>
        </>
      }
    >
      <p className="text-sm text-ink-700">{children}</p>
    </Dialog>
  );
}

function PreviewDialog({ surveyId, onClose }: { surveyId: string; onClose: () => void }) {
  const preview = useQuery({
    queryKey: ["creator-preview", surveyId],
    queryFn: () => creatorApi.preview(surveyId),
    gcTime: 0,
  });
  const doc: PreviewDocument | undefined = preview.data;
  return (
    <Dialog
      open
      onClose={onClose}
      title="Participant preview"
      description="The questionnaire exactly as participants receive it."
      size="lg"
    >
      {preview.isPending && <Spinner />}
      {preview.isError && <ErrorState error={preview.error} />}
      {doc && (
        <ol className="space-y-4">
          {doc.questions.map((q, i) => (
            <li key={q.id} className="rounded-xl border border-mist-200 p-4">
              <p className="text-xs text-ink-500">
                {i + 1}. {QUESTION_TYPE_LABEL[q.question_type]} · {q.is_required ? "Required" : "Optional"}
              </p>
              <p className="mt-1 font-medium">{q.prompt}</p>
              {q.help_text && <p className="text-sm text-ink-500">{q.help_text}</p>}
              {q.options.length > 0 && (
                <ul className="mt-2 list-disc pl-5 text-sm">
                  {q.options.map((o) => (
                    <li key={o.id}>{o.label}</li>
                  ))}
                </ul>
              )}
              {q.question_type === "RATING" && <p className="mt-2 text-sm">Scale 1–5</p>}
            </li>
          ))}
          {doc.questions.length === 0 && <p className="text-sm text-ink-500">No questions yet.</p>}
          {doc.methodology_note && <p className="text-xs text-ink-500">{doc.methodology_note}</p>}
        </ol>
      )}
    </Dialog>
  );
}

function CoverSection({ survey }: { survey: CreatorSurvey }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [alt, setAlt] = useState(survey.cover_alt_text ?? "");
  const [localError, setLocalError] = useState<string | null>(null);
  const upload = useMutation({
    mutationFn: () => creatorApi.uploadCover(survey.id, file!, alt.trim() || undefined),
    onSuccess: (s) => {
      queryClient.setQueryData(["creator-survey", survey.id], s);
      setFile(null);
      if (input.current) input.current.value = "";
    },
  });
  const remove = useMutation({
    mutationFn: () => creatorApi.deleteCover(survey.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["creator-survey", survey.id] }),
  });
  const removed = survey.status === "REMOVED";

  function pick(f: File | undefined) {
    setLocalError(null);
    if (!f) return setFile(null);
    if (!COVER_TYPES.includes(f.type)) return setLocalError("Use a JPEG, PNG or WebP image.");
    if (f.size > COVER_MAX_BYTES) return setLocalError("The image must be 1.5 MiB or smaller.");
    setFile(f);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div>
        <p className="mb-2 text-sm font-medium">Current cover</p>
        <SurveyCover cover={survey.cover} className="h-48 rounded-2xl" />
        {!survey.cover && (
          <p className="mt-2 text-xs text-ink-500">No cover: participants see the gradient card.</p>
        )}
      </div>
      <div className="space-y-4">
        {removed ? (
          <Alert tone="warning">Removed surveys cannot change their cover.</Alert>
        ) : (
          <>
            <Field
              label="Image file"
              hint="JPEG, PNG or WebP; at most 1.5 MiB; at least 320×180 pixels. Metadata such as location is removed."
              error={
                localError ?? (upload.error instanceof ApiError ? upload.error.fieldErrors.image : undefined)
              }
            >
              {({ id, describedBy, invalid }) => (
                <input
                  ref={input}
                  id={id}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  aria-describedby={describedBy}
                  aria-invalid={invalid || undefined}
                  onChange={(e) => pick(e.target.files?.[0])}
                  className="block w-full text-sm file:mr-3 file:rounded-full file:border-0 file:bg-mist-100 file:px-4 file:py-2 file:text-sm file:font-medium"
                />
              )}
            </Field>
            <Field
              label="Alt text"
              hint="Describe the image for screen-reader users."
              error={upload.error instanceof ApiError ? upload.error.fieldErrors.alt_text : undefined}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  value={alt}
                  maxLength={200}
                  onChange={(e) => setAlt(e.target.value)}
                  aria-describedby={describedBy}
                  invalid={invalid}
                />
              )}
            </Field>
            {upload.isError &&
              !(upload.error instanceof ApiError && upload.error.code === "validation_error") && (
                <Alert tone="error" live>
                  {errorMessage(upload.error)}
                </Alert>
              )}
            {remove.isError && (
              <Alert tone="error" live>
                {errorMessage(remove.error)}
              </Alert>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => upload.mutate()}
                disabled={!file}
                loading={upload.isPending}
                icon={<ImagePlus aria-hidden className="size-4" />}
              >
                {survey.cover ? "Replace cover" : "Upload cover"}
              </Button>
              {survey.cover && (
                <Button variant="ghost" onClick={() => remove.mutate()} loading={remove.isPending}>
                  Remove cover
                </Button>
              )}
            </div>
            <p className="flex items-start gap-2 text-xs text-ink-500">
              <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0" /> Only use images you have the
              right to publish. Avoid photos where people can be identified.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
