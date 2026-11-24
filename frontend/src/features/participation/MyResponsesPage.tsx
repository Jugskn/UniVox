/**
 * My Responses: the surveys the API marks with your own participation status
 * (`viewer_participation`). No separate identity-linked history exists or is created; a
 * survey you can no longer discover is not listed here (documented limitation).
 */
import { useQuery } from "@tanstack/react-query";
import { Inbox } from "lucide-react";

import { surveysApi } from "@/api/endpoints";
import type { PublicSurvey } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { ButtonLink } from "@/components/ui/Button";
import { EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { SurveyTile } from "@/features/discovery/SurveyCards";

const MAX_PAGES = 10;

async function loadParticipated(signal: AbortSignal): Promise<PublicSurvey[]> {
  const out: PublicSurvey[] = [];
  for (let page = 1; page <= MAX_PAGES; page++) {
    const data = await surveysApi.list({ page, page_size: 100 }, { signal });
    out.push(
      ...data.results.filter((s) => s.viewer_participation && s.viewer_participation !== "NOT_PARTICIPATED"),
    );
    if (!data.next) break;
  }
  return out;
}

export function MyResponsesPage() {
  const { viewerKey } = useAuth();
  const query = useQuery({
    queryKey: ["my-responses", viewerKey],
    queryFn: ({ signal }) => loadParticipated(signal),
  });
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <h1 className="font-display text-2xl font-semibold">My Responses</h1>
      <p className="mt-1 text-sm text-white/75">
        Surveys you have answered or withdrawn from. Open a survey to revise or withdraw where allowed.
      </p>
      <div className="mt-6">
        {query.isPending && <PageLoader label="Loading your responses" />}
        {query.isError && <ErrorState dark error={query.error} onRetry={() => query.refetch()} />}
        {query.data && query.data.length === 0 && (
          <EmptyState
            dark
            icon={<Inbox aria-hidden className="size-8" />}
            title="No responses yet"
            action={
              <ButtonLink to="/" variant="glass">
                Find a survey
              </ButtonLink>
            }
          >
            When you answer a survey it will appear here.
          </EmptyState>
        )}
        {query.data && query.data.length > 0 && (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {query.data.map((s) => (
              <li key={s.id} className="flex">
                <SurveyTile survey={s} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
