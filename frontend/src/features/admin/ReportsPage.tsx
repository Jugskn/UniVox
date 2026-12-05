/**
 * Reports and logs: participation statistics (banded below five), refused-attempt
 * summaries (no accounts, IPs or answers), removal history, audit events and maintenance
 * runs. Read-only, from existing endpoints.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { adminApi } from "@/api/endpoints";
import type { CountBand } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { Badge } from "@/components/ui/Badge";
import { EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { cn, formatDate, formatDateTime } from "@/lib/format";
import { FilterSelect, Pager, SearchBox, Table, Toolbar, cellClass, humanize, rowClass } from "./shared";

const band = (b: CountBand | undefined) =>
  !b ? "—" : b.suppressed || b.count == null ? `<${b.minimum}` : String(b.count);

const TABS = [
  { key: "participation", label: "Participation" },
  { key: "attempts", label: "Refused attempts" },
  { key: "removals", label: "Removals" },
  { key: "audit", label: "Audit log" },
  { key: "maintenance", label: "Maintenance" },
] as const;
type TabKey = (typeof TABS)[number]["key"];

export function ReportsPage() {
  const [tab, setTab] = useState<TabKey>("participation");
  return (
    <>
      <PageHeader title="Reports & Logs" subtitle="Privacy-safe statistics and the audit trail." />
      <div
        role="tablist"
        aria-label="Reports"
        className="mb-3 flex flex-wrap gap-x-1 border-b border-mist-200 sm:mb-4"
      >
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            type="button"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap",
              tab === t.key
                ? "border-leaf-600 text-ink-900"
                : "border-transparent text-ink-500 hover:text-ink-900",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-label={TABS.find((t) => t.key === tab)!.label}>
        {tab === "participation" && <ParticipationTab />}
        {tab === "attempts" && <AttemptsTab />}
        {tab === "removals" && <RemovalsTab />}
        {tab === "audit" && <AuditTab />}
        {tab === "maintenance" && <MaintenanceTab />}
      </div>
    </>
  );
}

function useSurveyTitles() {
  const { viewerKey } = useAuth();
  const q = useQuery({
    queryKey: ["admin-survey-titles", viewerKey],
    queryFn: () => adminApi.surveys({ page_size: 100 }),
    staleTime: 60_000,
  });
  return new Map((q.data?.results ?? []).map((s) => [s.id, s.title]));
}

function ParticipationTab() {
  const { viewerKey } = useAuth();
  const [page, setPage] = useState(1);
  const titles = useSurveyTitles();
  const q = useQuery({
    queryKey: ["admin-participation-stats", viewerKey, page],
    queryFn: () => adminApi.participationStats({ page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  if (q.isPending) return <PageLoader />;
  if (q.isError) return <ErrorState error={q.error} />;
  return (
    <>
      <p className="mb-3 text-xs text-ink-500">
        Counts below five are shown as “&lt;5” for every audience, including administrators (D-029).
      </p>
      <Table
        caption="Participation statistics"
        head={["Survey", "Status", "Respondents", "Withdrawn", "Revised"]}
      >
        {q.data.results.map((r) => (
          <tr key={r.survey} className={rowClass}>
            <th scope="row" className={`${cellClass} font-medium`}>
              {titles.get(r.survey) ?? r.survey}
            </th>
            <td className={cellClass}>{r.status.toLowerCase()}</td>
            <td className={cellClass}>{band(r.respondents)}</td>
            <td className={cellClass}>{band(r.withdrawn)}</td>
            <td className={cellClass}>{band(r.revised)}</td>
          </tr>
        ))}
      </Table>
      <Pager page={page} count={q.data.count} pageSize={20} onPage={setPage} />
    </>
  );
}

function AttemptsTab() {
  const { viewerKey } = useAuth();
  const [days, setDays] = useState("7");
  const titles = useSurveyTitles();
  const q = useQuery({
    queryKey: ["admin-attempts", viewerKey, days],
    queryFn: () => adminApi.submissionAttempts({ days }),
  });
  return (
    <>
      <Toolbar>
        <FilterSelect
          label="Period"
          value={days}
          onChange={setDays}
          options={[
            { value: "1", label: "Last day" },
            { value: "7", label: "Last 7 days" },
            { value: "30", label: "Last 30 days" },
            { value: "90", label: "Last 90 days" },
          ]}
        />
      </Toolbar>
      {q.isPending && <PageLoader />}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          <section className="panel p-4">
            <h2 className="mb-2 font-semibold">By survey and reason</h2>
            {q.data.by_reason.length === 0 ? (
              <p className="text-sm text-ink-500">No refused attempts.</p>
            ) : (
              <ul className="divide-y divide-mist-200 text-sm">
                {q.data.by_reason.map((r, i) => (
                  <li key={i} className="flex justify-between gap-3 py-2">
                    <span>
                      {titles.get(r.survey) ?? r.survey} · {humanize(r.reason)}
                    </span>
                    <span className="tabular-nums">{r.count}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="panel p-4">
            <h2 className="mb-2 font-semibold">Top sources</h2>
            <p className="mb-2 text-xs text-ink-500">
              Keyed fingerprints of client addresses; no account, IP or answer is stored.
            </p>
            <ul className="divide-y divide-mist-200 text-sm">
              {q.data.top_sources.map((s) => (
                <li key={s.source} className="flex justify-between py-2">
                  <code className="text-xs">{s.source}</code>
                  <span>{s.count}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </>
  );
}

function RemovalsTab() {
  const { viewerKey } = useAuth();
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["admin-removals", viewerKey, page],
    queryFn: () => adminApi.removals({ page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  if (q.isPending) return <PageLoader />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data.results.length) return <EmptyState title="No removals" />;
  return (
    <>
      <Table
        caption="Survey removals"
        head={["Survey", "Removed", "Category", "Status before", "Kept until"]}
      >
        {q.data.results.map((r) => (
          <tr key={r.id} className={rowClass}>
            <th scope="row" className={`${cellClass} font-medium`}>
              {r.survey_title}
            </th>
            <td className={`${cellClass} text-xs`}>{formatDateTime(r.removed_at)}</td>
            <td className={cellClass}>
              <Badge tone="red">{humanize(r.reason_category.toLowerCase())}</Badge>
            </td>
            <td className={cellClass}>{String(r.status_before_removal).toLowerCase()}</td>
            <td className={`${cellClass} text-xs`}>{formatDate(r.retain_until)}</td>
          </tr>
        ))}
      </Table>
      <Pager page={page} count={q.data.count} pageSize={20} onPage={setPage} />
    </>
  );
}

function AuditTab() {
  const { viewerKey } = useAuth();
  const [prefix, setPrefix] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({
    queryKey: ["admin-audit", viewerKey, prefix, page],
    queryFn: () => adminApi.auditEvents({ action_prefix: prefix, page, page_size: 25 }),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <Toolbar>
        <SearchBox
          label="Action prefix, e.g. survey."
          value={prefix}
          onChange={(v) => {
            setPrefix(v.trim());
            setPage(1);
          }}
        />
      </Toolbar>
      {q.isPending && <PageLoader />}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && (
        <>
          <ul className="panel divide-y divide-mist-200">
            {q.data.results.map((e) => (
              <li key={e.id} className="p-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">{e.action}</span>
                  <time className="text-xs text-ink-500" dateTime={e.occurred_at}>
                    {formatDateTime(e.occurred_at)}
                  </time>
                </div>
                <p className="text-xs text-ink-500">
                  {e.target_type} {e.target_id && `· ${e.target_id}`}
                </p>
                <button
                  type="button"
                  className="mt-1 text-xs text-leaf-700 underline"
                  aria-expanded={open === e.id}
                  onClick={() => setOpen(open === e.id ? null : e.id)}
                >
                  {open === e.id ? "Hide details" : "Details"}
                </button>
                {open === e.id && (
                  <pre className="mt-2 max-h-60 overflow-auto rounded-lg bg-mist-50 p-2 text-xs">
                    {JSON.stringify(
                      { actor_id: e.actor_id, request_id: e.request_id, payload: e.payload },
                      null,
                      2,
                    )}
                  </pre>
                )}
              </li>
            ))}
            {q.data.results.length === 0 && <li className="p-3 text-sm text-ink-500">No events.</li>}
          </ul>
          <Pager page={page} count={q.data.count} pageSize={25} onPage={setPage} />
        </>
      )}
    </>
  );
}

function MaintenanceTab() {
  const { viewerKey } = useAuth();
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["admin-maintenance", viewerKey, page],
    queryFn: () => adminApi.maintenanceRuns({ page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  if (q.isPending) return <PageLoader />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data.results.length)
    return (
      <EmptyState title="No maintenance runs recorded">
        Runs appear after `run_maintenance` executes.
      </EmptyState>
    );
  return (
    <>
      <Table caption="Maintenance runs" head={["Task", "Started", "Trigger", "Status", "Summary"]}>
        {q.data.results.map((r) => (
          <tr key={r.id} className={rowClass}>
            <th scope="row" className={`${cellClass} font-medium`}>
              {r.task}
              {r.dry_run && <Badge className="ml-2">dry run</Badge>}
            </th>
            <td className={`${cellClass} text-xs`}>{formatDateTime(r.started_at)}</td>
            <td className={cellClass}>{r.trigger}</td>
            <td className={cellClass}>
              <Badge tone={r.status === "SUCCEEDED" ? "green" : r.status === "FAILED" ? "red" : "gray"}>
                {String(r.status).toLowerCase()}
              </Badge>
            </td>
            <td className={`${cellClass} text-xs`}>
              <code className="break-all">{JSON.stringify(r.summary)}</code>
            </td>
          </tr>
        ))}
      </Table>
      <Pager page={page} count={q.data.count} pageSize={20} onPage={setPage} />
    </>
  );
}
