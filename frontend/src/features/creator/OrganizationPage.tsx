import { useQueries } from "@tanstack/react-query";
import { BadgeCheck, Users } from "lucide-react";

import { asList, orgApi } from "@/api/endpoints";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ErrorState, Spinner } from "@/components/ui/Feedback";
import { formatDate } from "@/lib/format";

/** The organizations this creator represents, with their active representatives. */
export function OrganizationPage() {
  const { me, viewerKey } = useAuth();
  const orgs = me?.creator_organizations ?? [];
  const details = useQueries({
    queries: orgs.map((o) => ({ queryKey: ["org", viewerKey, o.id], queryFn: () => orgApi.detail(o.id) })),
  });
  const teams = useQueries({
    queries: orgs.map((o) => ({ queryKey: ["org-team", viewerKey, o.id], queryFn: () => orgApi.team(o.id) })),
  });
  return (
    <>
      <PageHeader
        title="Organization"
        subtitle="Accreditation and representatives. Creator access is assigned by administrators."
      />
      <div className="space-y-4">
        {orgs.map((o, i) => {
          const detail = details[i];
          const team = teams[i];
          return (
            <section key={o.id} className="panel space-y-4 p-5" aria-labelledby={`org-${o.id}`}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2
                    id={`org-${o.id}`}
                    className="flex items-center gap-2 font-display text-lg font-semibold"
                  >
                    {o.name} <BadgeCheck aria-hidden className="size-5 text-leaf-700" />
                  </h2>
                  {detail?.data && (
                    <p className="text-sm text-ink-500">
                      {detail.data.acronym && `${detail.data.acronym} · `}Accredited{" "}
                      {formatDate(detail.data.accredited_at)} · You are a creator since {formatDate(o.since)}
                    </p>
                  )}
                </div>
              </div>
              {detail?.data?.description && <p className="text-sm text-ink-700">{detail.data.description}</p>}
              {detail?.isError && <ErrorState error={detail.error} />}
              <div>
                <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold">
                  <Users aria-hidden className="size-4" /> Active representatives
                </h3>
                {team?.isPending && <Spinner />}
                {team?.isError && <ErrorState error={team.error} />}
                {team?.data && (
                  <ul className="divide-y divide-mist-200 text-sm">
                    {asList(team.data).map((m) => (
                      <li key={m.id} className="flex justify-between py-2">
                        <span>{m.display_name || "Representative"}</span>
                        <span className="text-ink-500">since {formatDate(m.start_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
          );
        })}
      </div>
    </>
  );
}
