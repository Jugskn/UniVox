/**
 * Admin overview from real endpoints only: survey counts, pending accreditations and
 * moderation, recent audited actions, and audited activity per day (audit event counts).
 */
import { useQueries, useQuery } from "@tanstack/react-query";
import { BarChart3, MessageSquareWarning, Radio, ShieldCheck } from "lucide-react";
import { Link } from "react-router";

import { adminApi } from "@/api/endpoints";
import { useAuth } from "@/auth/AuthProvider";
import { MetricCard, PageHeader } from "@/components/layout/DashboardShell";
import { ErrorState, Spinner } from "@/components/ui/Feedback";
import { formatDateTime } from "@/lib/format";
import { humanize } from "./shared";

function lastDays(n: number): { label: string; after: string; before: string }[] {
  const out = [];
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  for (let i = n - 1; i >= 0; i--) {
    const start = new Date(today);
    start.setDate(today.getDate() - i);
    const end = new Date(start);
    end.setDate(start.getDate() + 1);
    out.push({
      label: start.toLocaleDateString("en-PH", { month: "short", day: "numeric" }),
      after: start.toISOString(),
      before: end.toISOString(),
    });
  }
  return out;
}

export function AdminDashboardPage() {
  const { viewerKey } = useAuth();
  const metrics = useQueries({
    queries: [
      { queryKey: ["admin-count", viewerKey, "surveys"], queryFn: () => adminApi.surveys({ page_size: 1 }) },
      {
        queryKey: ["admin-count", viewerKey, "active"],
        queryFn: () => adminApi.surveys({ status: "ACTIVE", page_size: 1 }),
      },
      {
        queryKey: ["admin-count", viewerKey, "accreditation"],
        queryFn: () => adminApi.accreditationRequests({ status: "PENDING", page_size: 1 }),
      },
      {
        queryKey: ["admin-count", viewerKey, "moderation"],
        queryFn: () => adminApi.moderation({ status: "PENDING", page_size: 1 }),
      },
    ],
  });
  const recent = useQuery({
    queryKey: ["admin-audit", viewerKey, "recent"],
    queryFn: () => adminApi.auditEvents({ page_size: 6, ordering: "-occurred_at" }),
  });
  const days = lastDays(7);
  const activity = useQueries({
    queries: days.map((d) => ({
      queryKey: ["admin-activity", viewerKey, d.after],
      queryFn: () =>
        adminApi.auditEvents({ occurred_after: d.after, occurred_before: d.before, page_size: 1 }),
    })),
  });
  const v = (i: number) => (metrics[i]?.data ? metrics[i]!.data!.count : "…");
  const counts = activity.map((a) => a.data?.count ?? 0);
  const max = Math.max(1, ...counts);

  return (
    <>
      <PageHeader title="Admin Dashboard" subtitle="Oversee surveys, users, and platform activity." />
      <div className="grid grid-cols-2 gap-2 sm:gap-4 xl:grid-cols-4">
        <MetricCard icon={<BarChart3 />} value={v(0)} label="Total surveys" tone="green" />
        <MetricCard icon={<Radio />} value={v(1)} label="Active" tone="blue" />
        <MetricCard icon={<ShieldCheck />} value={v(2)} label="Pending accreditations" tone="amber" />
        <MetricCard
          icon={<MessageSquareWarning />}
          value={v(3)}
          label="Text awaiting moderation"
          tone="violet"
        />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="panel p-5" aria-labelledby="recent-h">
          <div className="flex items-center justify-between">
            <h2 id="recent-h" className="font-semibold">
              Recent actions
            </h2>
            <Link to="/admin/logs" className="text-sm text-leaf-700 hover:underline">
              All logs
            </Link>
          </div>
          {recent.isPending && <Spinner />}
          {recent.isError && <ErrorState error={recent.error} />}
          {recent.data && (
            <ul className="mt-3 divide-y divide-mist-200">
              {recent.data.results.map((e) => (
                <li key={e.id} className="flex items-start justify-between gap-3 py-2.5 text-sm">
                  <div className="min-w-0">
                    <p className="font-medium">{humanize(e.action)}</p>
                    <p className="truncate text-xs text-ink-500">{e.target_type}</p>
                  </div>
                  <time className="shrink-0 text-xs text-ink-500" dateTime={e.occurred_at}>
                    {formatDateTime(e.occurred_at)}
                  </time>
                </li>
              ))}
              {recent.data.results.length === 0 && (
                <li className="py-3 text-sm text-ink-500">No audited actions yet.</li>
              )}
            </ul>
          )}
        </section>
        <section className="panel p-5" aria-labelledby="activity-h">
          <h2 id="activity-h" className="font-semibold">
            Platform activity
          </h2>
          <p className="text-xs text-ink-500">Audited actions per day, last 7 days.</p>
          <div className="mt-4 flex h-44 gap-2" aria-hidden>
            {counts.map((c, i) => (
              <div key={days[i]!.after} className="flex h-full flex-1 flex-col items-center gap-1">
                <span className="text-[0.7rem] text-ink-500 tabular-nums">{c}</span>
                <div className="flex w-full flex-1 items-end">
                  <div
                    className="w-full rounded-t bg-leaf-500"
                    style={{ height: `${(c / max) * 100}%`, minHeight: c ? 4 : 1 }}
                  />
                </div>
                <span className="text-center text-[0.7rem] leading-tight text-ink-500">{days[i]!.label}</span>
              </div>
            ))}
          </div>
          {/* A table ignores the 1px sr-only box and would stretch the page: wrap it. */}
          <div className="sr-only">
            <table>
              <caption>Audited actions per day</caption>
              <tbody>
                {counts.map((c, i) => (
                  <tr key={days[i]!.after}>
                    <th scope="row">{days[i]!.label}</th>
                    <td>{c}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}
