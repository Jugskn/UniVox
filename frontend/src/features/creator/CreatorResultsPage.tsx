/**
 * Creator oversight results (D-033): aggregates whatever the public release timing, still
 * withheld below five. Written answers: private surveys show identifier-redacted text
 * (D-038), public-text surveys only the approved public versions.
 */
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";

import { creatorApi } from "@/api/endpoints";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { StatusBadge } from "@/components/ui/Badge";
import { ErrorState, PageLoader } from "@/components/ui/Feedback";
import { ResultsBody } from "@/features/results/ResultsPanel";
import { useLiveResults } from "@/features/results/useLiveResults";
import { AUDIENCE_LABEL, TIMING_LABEL } from "@/lib/format";

export function CreatorResultsPage() {
  const { id = "" } = useParams();
  const { viewerKey, refresh } = useAuth();
  const survey = useQuery({
    queryKey: ["creator-survey", id],
    queryFn: () => creatorApi.get(id),
    retry: false,
  });
  const results = useLiveResults(id, (sid, o) => creatorApi.results(sid, o), {
    viewerKey,
    enabled: survey.isSuccess,
    onSessionEnded: () => void refresh(),
  });
  if (survey.isPending) return <PageLoader />;
  if (survey.isError) return <ErrorState error={survey.error} />;
  const s = survey.data;
  const privateText = s.text_response_visibility !== "PUBLIC_AFTER_MODERATION";
  return (
    <>
      <Link
        to={`/creator/surveys/${s.id}`}
        className="mb-1 inline-flex min-h-10 items-center gap-1 text-sm text-ink-500 hover:text-ink-900"
      >
        <ArrowLeft aria-hidden className="size-4" /> Back to survey
      </Link>
      <PageHeader
        title={s.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={(s.effective_status as typeof s.status) ?? s.status} />
            Public release: {TIMING_LABEL[s.results_timing ?? ""]} ·{" "}
            {AUDIENCE_LABEL[s.results_audience ?? ""]}
          </span>
        }
      />
      <p className="mb-4 text-sm text-ink-500">
        You see combined results only — never who answered what.{" "}
        {privateText
          ? "Written answers are private to your organization and shown with identifiers removed; they are not guaranteed anonymous, so treat them with care."
          : "Written answers appear only after an administrator approves a de-identified public copy."}
      </p>
      <ResultsBody
        state={results}
        tone="light"
        onRetryLive={results.retryLive}
        onRefresh={results.refresh}
        textLabel={
          privateText ? "Show written answers (identifiers removed)" : "Show approved public answers"
        }
        loadText={(qid, page) => creatorApi.textResponses(s.id, qid, page)}
      />
    </>
  );
}
