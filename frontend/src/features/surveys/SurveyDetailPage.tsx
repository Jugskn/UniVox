/**
 * Survey detail: what the survey is, who can answer, how results are released, the
 * viewer's own state and actions, and the results section (live where allowed).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  BadgeCheck,
  CalendarDays,
  Eye,
  Globe2,
  Languages,
  ListChecks,
  PenLine,
  ShieldCheck,
  Undo2,
  Users,
} from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";

import { surveysApi } from "@/api/endpoints";
import type { PublicSurveyDetail } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { GlassStatusPill } from "@/components/ui/Badge";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Alert, PageLoader } from "@/components/ui/Feedback";
import { SurveyCover } from "@/features/discovery/SurveyCover";
import { WithdrawDialog } from "@/features/participation/WithdrawDialog";
import { resultsKnownDenial } from "@/features/results/access";
import { ResultsBody } from "@/features/results/ResultsPanel";
import { useLiveResults } from "@/features/results/useLiveResults";
import {
  AUDIENCE_LABEL,
  LANGUAGE_LABEL,
  TIMING_DESCRIPTION,
  TIMING_LABEL,
  formatDateTime,
} from "@/lib/format";
import { participationView } from "./eligibility";

export function SurveyDetailPage() {
  const { id = "" } = useParams();
  const { me, viewerKey, isCreator, isAdmin, refresh: refreshMe } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const flash = (location.state as { flash?: string } | null)?.flash;
  const [withdrawOpen, setWithdrawOpen] = useState(false);
  const [withdrawn, setWithdrawn] = useState<string | null>(null);

  const survey = useQuery({
    queryKey: ["survey", viewerKey, id],
    queryFn: ({ signal }) => surveysApi.detail(id, { signal }),
    retry: false,
  });
  const participation = useQuery({
    queryKey: ["participation", viewerKey, id],
    queryFn: () => surveysApi.participation(id),
    enabled: Boolean(me) && survey.isSuccess,
    retry: false,
  });
  const results = useLiveResults(id, (sid, o) => surveysApi.results(sid, o), {
    viewerKey,
    enabled: survey.isSuccess && survey.data.status !== "SCHEDULED",
    knownDenial: survey.isSuccess
      ? resultsKnownDenial(survey.data, { signedIn: Boolean(me), isCreator, isAdmin })
      : null,
    connectDelayMs: 150,
    onSessionEnded: () => void refreshMe(),
  });

  if (survey.isPending) return <PageLoader label="Loading survey" />;
  if (survey.isError)
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <Alert dark tone="warning" title="Survey not available">
          This survey does not exist, was removed, or is not shared with you.
        </Alert>
        <ButtonLink to="/browse" variant="glass" className="mt-4">
          Browse surveys
        </ButtonLink>
      </div>
    );

  const s = survey.data;
  const view = participationView(s.viewer_eligibility, participation.data, Boolean(me));
  const open = s.status === "ACTIVE" && s.accepting_responses;

  return (
    <div className="mx-auto max-w-6xl px-3 py-2 sm:px-6 sm:py-8">
      <Link
        to="/"
        className="inline-flex min-h-10 items-center gap-1.5 text-sm text-white/75 hover:text-white"
      >
        <ArrowLeft aria-hidden className="size-4" /> All surveys
      </Link>

      {flash === "submitted" && (
        <Alert dark tone="success" title="Thank you — your answers were submitted" className="mt-4" live>
          You are counted once.{" "}
          {s.allow_response_revision ? "You can revise your answers while the survey is open." : ""}
        </Alert>
      )}
      {flash === "revised" && (
        <Alert dark tone="success" title="Your revision was saved" className="mt-4" live>
          Your previous answers were replaced. You are still counted once.
        </Alert>
      )}
      {withdrawn && (
        <Alert dark tone="info" title="Your response was withdrawn" className="mt-4" live>
          {withdrawn === "WITHDRAWN"
            ? "Your answers were deleted and no longer count in the results."
            : "The survey had closed, so its frozen results stay unchanged. Your answers are no longer linked to your account."}
        </Alert>
      )}

      <div className="mt-1 grid grid-cols-1 gap-3 sm:mt-4 sm:gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
        <article className="glass-strong overflow-hidden rounded-3xl" aria-labelledby="survey-title">
          <SurveyCover seed={s.id} cover={s.cover} className="h-32 sm:h-56 lg:h-64">
            <div className="absolute top-3 left-3 sm:top-4 sm:left-4">
              <GlassStatusPill status={s.status} />
            </div>
          </SurveyCover>
          <div className="space-y-3 p-4 sm:space-y-5 sm:p-7">
            <div>
              <h1
                id="survey-title"
                className="font-display text-xl leading-snug font-semibold wrap-anywhere sm:text-3xl"
              >
                {s.title}
              </h1>
              <p className="mt-2 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm text-white/80">
                {s.organization_detail.name} <BadgeCheck aria-hidden className="size-4 text-leaf-400" />
                <span className="text-white/60">· Accredited Organization</span>
              </p>
            </div>
            {s.description && (
              <p className="text-sm leading-relaxed wrap-anywhere whitespace-pre-line text-white/90 sm:text-base">
                {s.description}
              </p>
            )}
            <Facts s={s} />
          </div>
        </article>

        <aside className="space-y-3 sm:space-y-4" aria-label="Your participation">
          <div
            className="glass rounded-2xl p-4 sm:rounded-3xl sm:p-5"
            data-testid="participation-panel"
            data-state={view.kind}
          >
            <h2 className="font-display text-lg font-semibold">{view.title}</h2>
            <p className="mt-1 text-sm text-white/80">{view.detail}</p>
            {view.kind === "ineligible" && view.reasons.length > 0 && (
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-white/80">
                {view.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
            <div className="mt-4 flex flex-col gap-2">
              {view.kind === "sign-in" && (
                <ButtonLink to={`/login?next=${encodeURIComponent(`/surveys/${s.id}`)}`}>
                  Sign in to answer
                </ButtonLink>
              )}
              {view.kind === "can-answer" && (
                <ButtonLink
                  to={`/surveys/${s.id}/answer`}
                  size="lg"
                  icon={<PenLine aria-hidden className="size-4" />}
                >
                  Answer survey
                </ButtonLink>
              )}
              {view.kind === "submitted" && view.canRevise && (
                <ButtonLink
                  to={`/surveys/${s.id}/revise`}
                  variant="outline-light"
                  icon={<PenLine aria-hidden className="size-4" />}
                >
                  Review and revise answers
                </ButtonLink>
              )}
              {view.kind === "submitted" && view.canWithdraw && (
                <Button
                  variant="glass"
                  onClick={() => setWithdrawOpen(true)}
                  icon={<Undo2 aria-hidden className="size-4" />}
                >
                  Withdraw my response
                </Button>
              )}
            </div>
            {participation.data?.submitted_at && (
              <p className="mt-3 text-xs text-white/65">
                Submitted {formatDateTime(participation.data.submitted_at)}
                {participation.data.revision_count > 0 &&
                  ` · revised ${participation.data.revision_count} time${participation.data.revision_count === 1 ? "" : "s"}`}
              </p>
            )}
          </div>
          <div className="glass rounded-2xl p-4 text-sm text-white/80 sm:rounded-3xl sm:p-5">
            <p className="flex items-center gap-2 font-semibold text-white">
              <ShieldCheck aria-hidden className="size-4 text-leaf-400" /> Privacy
            </p>
            <p className="mt-1">
              Your answers are stored separately from your account. Organizers and administrators only see
              combined results, never who answered what, and nothing is shown until at least five people
              respond.
            </p>
          </div>
        </aside>
      </div>

      {s.status !== "SCHEDULED" && (
        <div className="mt-5 sm:mt-8">
          <ResultsBody
            state={results}
            tone="dark"
            audience={s.results.audience}
            onRetryLive={results.retryLive}
            onRefresh={results.refresh}
            loadText={
              s.results.text_responses === "PUBLIC_AFTER_MODERATION"
                ? (qid, page) => surveysApi.textResponses(s.id, qid, page)
                : undefined
            }
          />
        </div>
      )}

      <WithdrawDialog
        surveyId={s.id}
        surveyOpen={open}
        open={withdrawOpen}
        onClose={() => setWithdrawOpen(false)}
        onDone={(r) => {
          setWithdrawOpen(false);
          setWithdrawn(r.status);
          navigate(".", { replace: true, state: null });
          void queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
        }}
      />
    </div>
  );
}

function Facts({ s }: { s: PublicSurveyDetail }) {
  const row = "flex min-w-0 items-start gap-2 wrap-break-word sm:gap-3";
  const icon = "mt-0.5 size-4 shrink-0 text-leaf-400";
  return (
    <dl className="grid grid-cols-1 gap-3 rounded-2xl bg-forest-950/40 p-3 text-[0.8125rem] min-[22.5rem]:grid-cols-2 sm:gap-4 sm:p-4 sm:text-sm">
      <div className={row}>
        <CalendarDays aria-hidden className={icon} />
        <div>
          <dt className="text-white/60">Opens</dt>
          <dd>{formatDateTime(s.starts_at)}</dd>
          <dt className="mt-1 text-white/60">Closes</dt>
          <dd>{s.ends_at ? formatDateTime(s.ends_at) : "When the organizers close it"}</dd>
        </div>
      </div>
      <div className={row}>
        <Users aria-hidden className={icon} />
        <div>
          <dt className="text-white/60">Who can answer</dt>
          <dd>{s.eligibility.label}</dd>
        </div>
      </div>
      <div className={`${row} min-[22.5rem]:col-span-2 sm:col-span-1`}>
        <Eye aria-hidden className={icon} />
        <div>
          <dt className="text-white/60">Results</dt>
          <dd>
            {TIMING_LABEL[s.results.timing] ?? s.results.timing} ·{" "}
            {AUDIENCE_LABEL[s.results.audience] ?? s.results.audience}
          </dd>
          <dd className="text-xs text-white/65">{TIMING_DESCRIPTION[s.results.timing]}</dd>
        </div>
      </div>
      <div className={row}>
        <ListChecks aria-hidden className={icon} />
        <div>
          <dt className="text-white/60">Questions</dt>
          <dd>
            {s.question_count} ·{" "}
            {s.allow_response_revision ? "Revisions allowed while open" : "No revisions after submitting"}
          </dd>
          <dd className="text-xs text-white/65">
            Written answers:{" "}
            {s.results.text_responses === "PUBLIC_AFTER_MODERATION"
              ? "may be shown publicly after moderation and de-identification"
              : "private to the organizers (with identifiers removed)"}
          </dd>
        </div>
      </div>
      <div className={row}>
        <Languages aria-hidden className={icon} />
        <div>
          <dt className="text-white/60">Language</dt>
          <dd>{LANGUAGE_LABEL[s.language] ?? s.language}</dd>
        </div>
      </div>
      <div className={`${row} min-[22.5rem]:col-span-2 sm:col-span-1`}>
        <Globe2 aria-hidden className={icon} />
        <div>
          <dt className="text-white/60">Method</dt>
          <dd className="text-xs text-white/80">
            {s.methodology_note || "Voluntary survey; not a representative sample."}
          </dd>
        </div>
      </div>
    </dl>
  );
}
