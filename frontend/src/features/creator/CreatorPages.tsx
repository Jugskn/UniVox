import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import {
  BadgeCheck,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
  Eye,
  FilePlus2,
  PencilLine,
  Radio,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { creatorApi } from "@/api/endpoints";
import type { CreatorSurvey, SurveyStatus } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { MetricCard, PageHeader } from "@/components/layout/DashboardShell";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { ButtonLink } from "@/components/ui/Button";
import { EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { TIMING_LABEL, cn, formatDate } from "@/lib/format";

const TIMING_TONE = { LIVE: "green", AFTER_CLOSING: "violet", AFTER_PARTICIPATION: "blue" } as const;

export function TimingBadge({ timing }: { timing: string }) {
  return (
    <Badge tone={TIMING_TONE[timing as keyof typeof TIMING_TONE] ?? "gray"}>
      {TIMING_LABEL[timing] ?? timing}
    </Badge>
  );
}

function effective(s: CreatorSurvey): SurveyStatus {
  return (s.effective_status as SurveyStatus | undefined) ?? s.status;
}

export function SurveyTable({ surveys, empty }: { surveys: CreatorSurvey[]; empty: React.ReactNode }) {
  if (!surveys.length) return <>{empty}</>;
  return (
    <div className="panel @container overflow-hidden">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Surveys</caption>
        <thead className="hidden bg-mist-50 text-xs text-ink-500 @3xl:table-header-group">
          <tr>
            <th scope="col" className="px-4 py-3 font-medium">
              Survey title
            </th>
            <th scope="col" className="px-4 py-3 font-medium">
              Results mode
            </th>
            <th scope="col" className="px-4 py-3 font-medium">
              Dates
            </th>
            <th scope="col" className="px-4 py-3 font-medium">
              Status
            </th>
            <th scope="col" className="px-4 py-3">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-mist-200">
          {surveys.map((s) => {
            const status = effective(s);
            return (
              <tr
                key={s.id}
                className="flex flex-wrap items-center gap-x-2 gap-y-1.5 px-3 py-2.5 @3xl:table-row @3xl:p-0"
              >
                <th
                  scope="row"
                  className="basis-full leading-snug font-medium wrap-anywhere @3xl:px-4 @3xl:py-3"
                >
                  <Link
                    to={`/creator/surveys/${s.id}`}
                    className="text-ink-900 hover:text-leaf-700 hover:underline"
                  >
                    {s.title}
                  </Link>
                  <p className="text-xs font-normal text-ink-500">{s.organization_detail.name}</p>
                </th>
                <td className="@3xl:px-4 @3xl:py-3">
                  <TimingBadge timing={s.results_timing ?? ""} />
                </td>
                <td className="min-w-0 flex-1 text-xs text-ink-500 @max-3xl:order-2 @max-3xl:basis-36 @3xl:px-4 @3xl:py-3">
                  {s.starts_at ? formatDate(s.starts_at) : "Opens on publish"} –{" "}
                  {s.ends_at ? formatDate(s.ends_at) : "no end"}
                </td>
                <td className="@3xl:px-4 @3xl:py-3">
                  <StatusBadge status={status} />
                </td>
                <td className="ml-auto @max-3xl:order-3 @3xl:px-4 @3xl:py-3">
                  <div className="flex gap-1 @3xl:justify-end">
                    <Link
                      to={`/creator/surveys/${s.id}`}
                      className="inline-flex min-h-9 items-center gap-1 rounded-full px-3 text-xs font-medium text-ink-700 hover:bg-mist-100"
                    >
                      <PencilLine aria-hidden className="size-3.5" /> {status === "DRAFT" ? "Edit" : "Manage"}
                      <span className="sr-only">: {s.title}</span>
                    </Link>
                    {status !== "DRAFT" && status !== "SCHEDULED" && (
                      <Link
                        to={`/creator/surveys/${s.id}/results`}
                        className="inline-flex min-h-9 items-center gap-1 rounded-full px-3 text-xs font-medium text-ink-700 hover:bg-mist-100"
                      >
                        <BarChart3 aria-hidden className="size-3.5" /> Results
                        <span className="sr-only">: {s.title}</span>
                      </Link>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function CreatorDashboardPage() {
  const { me, viewerKey } = useAuth();
  const statuses: SurveyStatus[] = ["ACTIVE", "SCHEDULED", "DRAFT", "CLOSED"];
  const counts = useQueries({
    queries: statuses.map((status) => ({
      queryKey: ["creator-count", viewerKey, status],
      queryFn: () => creatorApi.list({ status, page_size: 1 }),
    })),
  });
  const recent = useQuery({
    queryKey: ["creator-surveys", viewerKey, "recent"],
    queryFn: () => creatorApi.list({ page_size: 8 }),
  });
  const org = me?.creator_organizations[0];
  const n = (i: number) => (counts[i]?.data ? counts[i]!.data!.count : "…");

  return (
    <>
      <PageHeader
        title="Surveyor Dashboard"
        subtitle="Manage your surveys and track campus responses."
        aside={
          org && (
            <div className="flex items-center gap-2 rounded-xl border border-mist-200 bg-white px-3 py-2">
              <BadgeCheck aria-hidden className="size-5 text-leaf-700" />
              <div className="text-xs">
                <p className="font-semibold text-ink-900">{org.name}</p>
                <p className="text-ink-500">Accredited Organization</p>
              </div>
            </div>
          )
        }
      />
      <div className="grid grid-cols-2 gap-2 sm:gap-4 xl:grid-cols-4">
        <MetricCard icon={<Radio />} value={n(0)} label="Active surveys" tone="green" />
        <MetricCard icon={<CalendarClock />} value={n(1)} label="Scheduled" tone="blue" />
        <MetricCard icon={<PencilLine />} value={n(2)} label="Drafts" tone="amber" />
        <MetricCard icon={<CheckCircle2 />} value={n(3)} label="Closed" tone="violet" />
      </div>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 sm:mt-8">
        <h2 className="font-display text-lg font-semibold">Recent surveys</h2>
        <ButtonLink to="/creator/surveys/new" size="sm" icon={<FilePlus2 aria-hidden className="size-4" />}>
          Create Survey
        </ButtonLink>
      </div>
      <div className="mt-3">
        {recent.isPending && <PageLoader />}
        {recent.isError && <ErrorState error={recent.error} onRetry={() => recent.refetch()} />}
        {recent.data && (
          <SurveyTable
            surveys={recent.data.results}
            empty={
              <EmptyState
                title="No surveys yet"
                action={<ButtonLink to="/creator/surveys/new">Create your first survey</ButtonLink>}
              >
                Drafts you create appear here.
              </EmptyState>
            }
          />
        )}
      </div>
    </>
  );
}

// The creator list filters on one stored status at a time (exact match).
const TABS = [
  { key: "all", label: "All", status: "" },
  { key: "DRAFT", label: "Drafts", status: "DRAFT" },
  { key: "SCHEDULED", label: "Scheduled", status: "SCHEDULED" },
  { key: "ACTIVE", label: "Active", status: "ACTIVE" },
  { key: "CLOSED", label: "Archived", status: "CLOSED" },
  { key: "REMOVED", label: "Removed", status: "REMOVED" },
] as const;

export function CreatorSurveyListPage() {
  const { viewerKey } = useAuth();
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const active = TABS.find((t) => t.key === tab)!;
  const query = useQuery({
    queryKey: ["creator-surveys", viewerKey, tab, search, page],
    queryFn: () => creatorApi.list({ status: active.status, search, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  const pages = query.data ? Math.max(1, Math.ceil(query.data.count / 20)) : 1;
  return (
    <>
      <PageHeader
        title="My Surveys"
        subtitle="Drafts, scheduled and live surveys of your organizations."
        actions={
          <ButtonLink to="/creator/surveys/new" size="sm" icon={<FilePlus2 aria-hidden className="size-4" />}>
            Create Survey
          </ButtonLink>
        }
      />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Survey groups"
          className="flex max-w-full flex-wrap gap-x-1 border-b border-mist-200"
        >
          {TABS.map((t) => (
            <button
              key={t.key}
              role="tab"
              type="button"
              aria-selected={tab === t.key}
              onClick={() => {
                setTab(t.key);
                setPage(1);
              }}
              className={cn(
                "-mb-px border-b-2 px-3 py-2 text-sm font-medium",
                tab === t.key
                  ? "border-leaf-600 text-ink-900"
                  : "border-transparent text-ink-500 hover:text-ink-900",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
        <label className="sr-only" htmlFor="creator-search">
          Search by title
        </label>
        <input
          id="creator-search"
          type="search"
          placeholder="Search by title"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          className="min-h-10 rounded-xl border border-mist-200 bg-white px-3 text-sm"
        />
      </div>
      <div role="tabpanel" aria-label={active.label}>
        {query.isPending && <PageLoader />}
        {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
        {query.data && (
          <SurveyTable surveys={query.data.results} empty={<EmptyState title="Nothing here yet" />} />
        )}
      </div>
      {pages > 1 && (
        <nav aria-label="Pagination" className="mt-4 flex items-center justify-end gap-3 text-sm">
          <button
            type="button"
            className="min-h-10 rounded-full px-3 py-1 hover:bg-mist-100 disabled:opacity-40"
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </button>
          <span>
            Page {page} of {pages}
          </span>
          <button
            type="button"
            className="min-h-10 rounded-full px-3 py-1 hover:bg-mist-100 disabled:opacity-40"
            disabled={page >= pages}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </nav>
      )}
    </>
  );
}

/** "Analytics": surveys with results to monitor (opened at least once). */
export function CreatorResultsIndexPage() {
  const { viewerKey } = useAuth();
  const query = useQuery({
    queryKey: ["creator-surveys", viewerKey, "with-results"],
    queryFn: async () => {
      const page = await creatorApi.list({ page_size: 100, ordering: "-updated_at" });
      return { ...page, results: page.results.filter((s) => ["ACTIVE", "CLOSED"].includes(effective(s))) };
    },
  });
  return (
    <>
      <PageHeader
        title="Analytics"
        subtitle="Aggregated results of your organizations' surveys. Figures stay withheld until at least five people respond."
      />
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && (
        <EmptyState title="No results yet">Results appear once a survey opens.</EmptyState>
      )}
      {query.data && query.data.results.length > 0 && (
        <ul className="grid grid-cols-1 gap-2 sm:gap-3 md:grid-cols-2 2xl:grid-cols-3">
          {query.data.results.map((s) => (
            <li key={s.id}>
              <Link
                to={`/creator/surveys/${s.id}/results`}
                className="panel flex h-full items-center justify-between gap-3 p-3 hover:border-leaf-500 sm:p-4"
              >
                <div className="min-w-0">
                  <p className="text-sm leading-snug font-medium wrap-anywhere sm:text-base">{s.title}</p>
                  <div className="mt-1 flex flex-wrap gap-2">
                    <StatusBadge status={effective(s)} />
                    <TimingBadge timing={s.results_timing ?? ""} />
                  </div>
                </div>
                <span className="flex shrink-0 items-center gap-1 text-sm text-leaf-700">
                  <Eye aria-hidden className="size-4" /> View <ChevronRight aria-hidden className="size-4" />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
