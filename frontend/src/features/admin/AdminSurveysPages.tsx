import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Lock, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { adminApi } from "@/api/endpoints";
import { errorMessage } from "@/api/errors";
import type { CountBand, RemovalCategory, SurveyStatus } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { Field, Select } from "@/components/ui/Form";
import { ResultsBody } from "@/features/results/ResultsPanel";
import { useLiveResults } from "@/features/results/useLiveResults";
import { AUDIENCE_LABEL, TIMING_LABEL, formatDate, formatDateTime } from "@/lib/format";
import {
  FilterSelect,
  Pager,
  ReasonDialog,
  SearchBox,
  Table,
  Toolbar,
  cellClass,
  humanize,
  rowClass,
} from "./shared";

const STATUS_OPTIONS = [
  { value: "", label: "Any status" },
  ...(["DRAFT", "SCHEDULED", "ACTIVE", "CLOSED", "REMOVED"] as const).map((s) => ({
    value: s,
    label: humanize(s.toLowerCase()),
  })),
];

export function AdminSurveysPage() {
  const { viewerKey } = useAuth();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: ["admin-surveys", viewerKey, search, status, page],
    queryFn: () => adminApi.surveys({ search, status, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title="Surveys"
        subtitle="Every survey across organizations. Administrators can close active surveys and remove published ones."
      />
      <Toolbar>
        <SearchBox
          label="Search title or organization"
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={STATUS_OPTIONS}
        />
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && <EmptyState title="No surveys found" />}
      {query.data && query.data.results.length > 0 && (
        <Table caption="Surveys" head={["Survey", "Organization", "Results", "Dates", "Status"]}>
          {query.data.results.map((s) => (
            <tr key={s.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                <Link to={`/admin/surveys/${s.id}`} className="hover:text-leaf-700 hover:underline">
                  {s.title}
                </Link>
              </th>
              <td className={cellClass}>{s.organization_detail.name}</td>
              <td className={`${cellClass} text-xs`}>
                {TIMING_LABEL[s.results_timing]} · {AUDIENCE_LABEL[s.results_audience]}
              </td>
              <td className={`${cellClass} text-xs text-ink-500`}>
                {s.starts_at ? formatDate(s.starts_at) : "Not scheduled"} –{" "}
                {s.ends_at ? formatDate(s.ends_at) : "no end"}
              </td>
              <td className={cellClass}>
                <StatusBadge status={(s.effective_status as SurveyStatus) ?? s.status} />
              </td>
            </tr>
          ))}
        </Table>
      )}
      {query.data && <Pager page={page} count={query.data.count} pageSize={20} onPage={setPage} />}
    </>
  );
}

function Band({ label, band }: { label: string; band: CountBand | undefined }) {
  return (
    <div className="panel p-2.5 sm:p-4">
      <p className="text-xs leading-snug text-ink-500">{label}</p>
      <p className="font-display text-base font-semibold sm:text-2xl">
        {band ? (band.suppressed || band.count == null ? `Fewer than ${band.minimum}` : band.count) : "…"}
      </p>
    </div>
  );
}

const REMOVAL_CATEGORIES: RemovalCategory[] = [
  "POLICY_VIOLATION",
  "MISLEADING",
  "HARASSMENT_OR_HATE",
  "PRIVACY_RISK",
  "SPAM",
  "ORGANIZATION_REQUEST",
  "OTHER",
];

export function AdminSurveyDetailPage() {
  const { id = "" } = useParams();
  const { viewerKey, refresh } = useAuth();
  const queryClient = useQueryClient();
  const [removeOpen, setRemoveOpen] = useState(false);
  const [category, setCategory] = useState<RemovalCategory>("POLICY_VIOLATION");
  const [closeOpen, setCloseOpen] = useState(false);
  const survey = useQuery({
    queryKey: ["admin-survey", viewerKey, id],
    queryFn: () => adminApi.survey(id),
    retry: false,
  });
  const status = (survey.data?.effective_status as SurveyStatus | undefined) ?? survey.data?.status;
  const opened = status === "ACTIVE" || status === "CLOSED" || status === "REMOVED";
  const participation = useQuery({
    queryKey: ["admin-participation", viewerKey, id],
    queryFn: () => adminApi.surveyParticipation(id),
    enabled: opened,
    retry: false,
  });
  const results = useLiveResults(id, (sid, o) => adminApi.surveyResults(sid, o), {
    viewerKey,
    enabled: opened,
    onSessionEnded: () => void refresh(),
  });
  const close = useMutation({
    mutationFn: () => adminApi.closeSurvey(id),
    onSuccess: () => {
      setCloseOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["admin-survey", viewerKey, id] });
    },
  });

  if (survey.isPending) return <PageLoader />;
  if (survey.isError) return <ErrorState error={survey.error} />;
  const s = survey.data;
  const removable = status === "SCHEDULED" || status === "ACTIVE" || status === "CLOSED";

  return (
    <>
      <Link
        to="/admin/surveys"
        className="mb-1 inline-flex min-h-10 items-center gap-1 text-sm text-ink-500 hover:text-ink-900"
      >
        <ArrowLeft aria-hidden className="size-4" /> Surveys
      </Link>
      <PageHeader
        title={s.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={status ?? s.status} /> {s.organization_detail.name}
          </span>
        }
        actions={
          <div className="flex flex-wrap gap-2">
            {status === "ACTIVE" && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setCloseOpen(true)}
                icon={<Lock aria-hidden className="size-4" />}
              >
                Close survey
              </Button>
            )}
            {removable && (
              <Button
                size="sm"
                variant="danger"
                onClick={() => setRemoveOpen(true)}
                icon={<Trash2 aria-hidden className="size-4" />}
              >
                Remove survey
              </Button>
            )}
          </div>
        }
      />
      {s.removal_record && (
        <Alert tone="error" className="mb-4" title="Removed">
          Category:{" "}
          {humanize(
            String((s.removal_record as Record<string, unknown>).reason_category ?? "").toLowerCase(),
          )}{" "}
          · {formatDateTime(String((s.removal_record as Record<string, unknown>).removed_at ?? ""))}
        </Alert>
      )}
      {s.revocation_cancellation && (
        <Alert tone="warning" className="mb-4" title="Returned to draft by accreditation revocation (D-034)">
          Kept with its original schedule until a retention policy is approved.
        </Alert>
      )}
      <dl className="panel mb-4 grid grid-cols-2 gap-3 p-3 text-sm wrap-break-word sm:mb-6 sm:gap-4 sm:p-5 lg:grid-cols-4">
        <div>
          <dt className="text-ink-500">Opens</dt>
          <dd>{formatDateTime(s.starts_at)}</dd>
        </div>
        <div>
          <dt className="text-ink-500">Closes</dt>
          <dd>{formatDateTime(s.ends_at)}</dd>
        </div>
        <div>
          <dt className="text-ink-500">Eligibility</dt>
          <dd>{s.eligibility?.label}</dd>
        </div>
        <div>
          <dt className="text-ink-500">Discovery</dt>
          <dd>{s.discoverability === "PUBLIC" ? "Public" : "Eligible members only"}</dd>
        </div>
        <div>
          <dt className="text-ink-500">Results</dt>
          <dd>
            {TIMING_LABEL[s.results_timing]} · {AUDIENCE_LABEL[s.results_audience]}
          </dd>
        </div>
        <div>
          <dt className="text-ink-500">Written answers</dt>
          <dd>{s.text_response_visibility === "PRIVATE" ? "Private" : "Public after moderation"}</dd>
        </div>
        <div>
          <dt className="text-ink-500">Questions</dt>
          <dd>{s.question_count}</dd>
        </div>
        <div>
          <dt className="text-ink-500">Archive until</dt>
          <dd>{formatDate(s.archive_until)}</dd>
        </div>
      </dl>

      {opened && (
        <section aria-labelledby="part-h" className="mb-6">
          <h2 id="part-h" className="mb-3 font-display text-lg font-semibold">
            Participation (privacy-banded)
          </h2>
          {participation.isError && <ErrorState error={participation.error} />}
          <div className="grid grid-cols-3 gap-2 sm:gap-3">
            <Band label="Counted respondents" band={participation.data?.respondents} />
            <Band label="Withdrawn" band={participation.data?.withdrawn} />
            <Band label="Revised" band={participation.data?.revised} />
          </div>
          {participation.data?.moderation && Object.keys(participation.data.moderation).length > 0 && (
            <p className="mt-2 flex flex-wrap gap-2 text-xs text-ink-500">
              Moderation:{" "}
              {Object.entries(participation.data.moderation).map(([k, n]) => (
                <Badge key={k}>
                  {k.toLowerCase()}: {n}
                </Badge>
              ))}
            </p>
          )}
        </section>
      )}
      {opened ? (
        <ResultsBody
          state={results}
          tone="light"
          onRetryLive={results.retryLive}
          onRefresh={results.refresh}
        />
      ) : (
        <p className="text-sm text-ink-500">Results exist once the survey opens.</p>
      )}

      <ReasonDialog
        open={removeOpen}
        onClose={() => setRemoveOpen(false)}
        title="Remove this survey?"
        description="Removal is permanent: the survey stops accepting responses and disappears from discovery. Results stay visible to administrators only."
        confirmLabel="Remove survey"
        danger
        reasonLabel="Note"
        reasonHint="Kept only in the 12-month audit log; the removal record keeps just the category (D-028)."
        onConfirm={async (note) => {
          await adminApi.removeSurvey(id, category, note);
          await queryClient.invalidateQueries({ queryKey: ["admin-survey", viewerKey, id] });
        }}
      >
        <Field label="Reason category" required>
          {({ id: fid }) => (
            <Select
              id={fid}
              value={category}
              onChange={(e) => setCategory(e.target.value as RemovalCategory)}
            >
              {REMOVAL_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {humanize(c.toLowerCase())}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </ReasonDialog>
      <Dialog
        open={closeOpen}
        onClose={() => setCloseOpen(false)}
        busy={close.isPending}
        title="Close this survey now?"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setCloseOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" loading={close.isPending} onClick={() => close.mutate()}>
              Close survey
            </Button>
          </>
        }
      >
        <p className="text-sm">
          It stops accepting responses immediately and its results are frozen as final.
        </p>
        {close.isError && (
          <Alert tone="error" className="mt-3" live>
            {errorMessage(close.error)}
          </Alert>
        )}
      </Dialog>
    </>
  );
}
