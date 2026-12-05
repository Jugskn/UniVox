import { BadgeCheck, CalendarDays, ListChecks, Users } from "lucide-react";
import { Link } from "react-router";

import { surveysApi } from "@/api/endpoints";
import type { PublicSurvey, QuestionResult, ResultsDocument } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { GlassStatusPill } from "@/components/ui/Badge";
import { useLiveResults } from "@/features/results/useLiveResults";
import { resultsKnownDenial } from "@/features/results/access";
import { cardAction } from "@/features/surveys/eligibility";
import { PARTICIPATION_LABEL, cn, formatNumber, formatPercent, formatRange, initials } from "@/lib/format";
import { SurveyCover } from "./SurveyCover";

function OrgFooter({ survey, respondents }: { survey: PublicSurvey; respondents: number | null }) {
  const org = survey.organization_detail;
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-white/10 pt-3">
      <div className="flex min-w-0 flex-1 basis-40 items-center gap-2.5">
        <span
          aria-hidden
          className="flex size-9 shrink-0 items-center justify-center rounded-full bg-amber-100 text-xs font-bold text-forest-900 ring-2 ring-amber-300/70"
        >
          {initials(org.acronym || org.name)}
        </span>
        <div className="min-w-0">
          <p className="flex items-start gap-1 text-sm leading-tight font-semibold">
            <span className="min-w-0 [overflow-wrap:anywhere]">{org.name}</span>
            <BadgeCheck aria-hidden className="size-4 shrink-0 self-start text-leaf-400" />
          </p>
          <p className="text-xs text-white/65">Accredited Organization</p>
        </div>
      </div>
      <p className="flex shrink-0 items-center gap-1.5 text-xs text-white/80">
        {respondents != null ? (
          <>
            <Users aria-hidden className="size-4" /> {formatNumber(respondents)} responses
          </>
        ) : (
          <>
            <ListChecks aria-hidden className="size-4" /> {survey.question_count} question
            {survey.question_count === 1 ? "" : "s"}
          </>
        )}
      </p>
    </div>
  );
}

function firstChoiceQuestion(questions: QuestionResult[]): QuestionResult | undefined {
  return questions.find(
    (q) =>
      !q.suppressed &&
      (q.question_type === "SINGLE_CHOICE" || q.question_type === "MULTIPLE_CHOICE") &&
      q.options?.length,
  );
}

/**
 * The main carousel card. It previews released results live, like the reference. Only this
 * card subscribes: phones render the neighbouring cards as `PeekSurveyCard` (no requests).
 */
export function ActiveSurveyCard({ survey }: { survey: PublicSurvey }) {
  const { me, viewerKey, isCreator, isAdmin } = useAuth();
  const knownDenial = resultsKnownDenial(survey, { signedIn: Boolean(me), isCreator, isAdmin });
  const live = useLiveResults(survey.id, (id, o) => surveysApi.results(id, o), {
    viewerKey,
    // Cards whose results are known to be withheld make no request at all (no 403 noise);
    // paging quickly through the carousel never opens a socket for a card you passed.
    knownDenial,
    connectDelayMs: 350,
  });
  return <SurveyCardView survey={survey} results={live.doc} />;
}

/** The same card without live results: for neighbours on phones. Makes no request. */
export function PeekSurveyCard({ survey }: { survey: PublicSurvey }) {
  return <SurveyCardView survey={survey} results={null} />;
}

function SurveyCardView({ survey, results }: { survey: PublicSurvey; results: ResultsDocument | null }) {
  const doc = results && !results.suppressed ? results : null;
  const preview = doc ? firstChoiceQuestion(doc.questions) : undefined;
  const range = formatRange(survey.starts_at, survey.ends_at);
  const participation = survey.viewer_participation;

  return (
    <article className="glass-strong overflow-hidden rounded-[1.4rem]" aria-labelledby={`card-${survey.id}`}>
      <SurveyCover
        key={survey.id}
        seed={survey.id}
        cover={survey.cover}
        // A minimum, not a fixed height: a long title grows the cover instead of covering the pills.
        className="flex min-h-[clamp(10rem,30svh,15rem)] flex-col md:min-h-72 lg:min-h-48 xl:min-h-56 2xl:min-h-72"
      >
        <div className="relative flex flex-wrap items-center justify-between gap-2 p-3">
          <GlassStatusPill status={survey.status} />
          {range && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-forest-950/75 px-3 py-1 text-xs font-medium text-white ring-1 ring-white/15 backdrop-blur">
              <CalendarDays aria-hidden className="size-3.5" /> {range}
            </span>
          )}
        </div>
        <h2
          id={`card-${survey.id}`}
          className="relative mx-4 mt-auto mb-3 line-clamp-3 font-display text-lg leading-snug font-semibold wrap-anywhere text-white drop-shadow sm:text-2xl"
        >
          <Link to={`/surveys/${survey.id}`} className="rounded after:absolute after:inset-0 hover:underline">
            {survey.title}
          </Link>
        </h2>
      </SurveyCover>
      <div className="space-y-3 p-3.5 sm:p-4">
        {preview ? (
          <div>
            <p className="sr-only">Current results for: {preview.prompt}</p>
            <ul className="space-y-2.5">
              {[...(preview.options ?? [])]
                .sort((a, b) => b.count - a.count)
                .slice(0, 3)
                .map((o) => (
                  <li key={o.id} className="flex items-center gap-3">
                    <span aria-hidden className="size-3 shrink-0 rounded-full bg-leaf-400" />
                    <div className="min-w-0 flex-1">
                      <div className="flex justify-between gap-3 text-sm font-medium">
                        <span className="truncate">{o.label}</span>
                        <span className="tabular-nums">{formatPercent(o.percent)}</span>
                      </div>
                      <div aria-hidden className="mt-1 h-1.5 rounded-full bg-white/15">
                        <div className="h-full rounded-full bg-leaf-500" style={{ width: `${o.percent}%` }} />
                      </div>
                    </div>
                  </li>
                ))}
            </ul>
          </div>
        ) : (
          <div className="space-y-2 text-sm text-white/85">
            {survey.description && (
              <p className="line-clamp-2 wrap-anywhere sm:line-clamp-3">{survey.description}</p>
            )}
            <p className="text-xs text-white/65">{survey.eligibility.label}</p>
            {results?.suppressed && (
              <p className="text-xs text-white/65">
                Results are withheld until at least {results.respondents.minimum} people respond.
              </p>
            )}
          </div>
        )}
        <OrgFooter survey={survey} respondents={doc?.respondents.count ?? null} />
        <div className="relative z-10 flex flex-wrap items-center justify-between gap-2">
          {participation && participation !== "NOT_PARTICIPATED" ? (
            <span className="text-xs font-medium text-leaf-300">{PARTICIPATION_LABEL[participation]}</span>
          ) : (
            <span />
          )}
          <Link
            to={`/surveys/${survey.id}`}
            className="inline-flex min-h-10 items-center rounded-full bg-leaf-700 px-4 text-sm font-semibold text-white hover:bg-leaf-800"
          >
            {cardAction(survey)}
            <span className="sr-only">: {survey.title}</span>
          </Link>
        </div>
      </div>
    </article>
  );
}

/** Neighbouring preview on desktop: cover, organization pill, title. No figures. */
export function SideSurveyCard({ survey }: { survey: PublicSurvey }) {
  return (
    <div className="glass overflow-hidden rounded-2xl opacity-85">
      <SurveyCover seed={survey.id} cover={survey.cover} className="h-36">
        <span className="absolute top-3 left-3 rounded-full bg-white/90 px-3 py-1 text-xs font-semibold text-forest-800">
          {survey.organization_detail.acronym || survey.organization_detail.name}
        </span>
      </SurveyCover>
      <div className="space-y-3 p-4">
        <p className="line-clamp-3 text-base leading-snug wrap-anywhere text-white">{survey.title}</p>
        <p className="flex items-center gap-1.5 text-xs text-white/70">
          <ListChecks aria-hidden className="size-4" /> {survey.question_count} question
          {survey.question_count === 1 ? "" : "s"}
        </p>
      </div>
    </div>
  );
}

/** A compact card for grids (Browse, My Responses). */
export function SurveyTile({ survey }: { survey: PublicSurvey }) {
  const range = formatRange(survey.starts_at, survey.ends_at);
  const p = survey.viewer_participation;
  return (
    <article
      className="glass group relative flex w-full overflow-hidden rounded-2xl sm:flex-col"
      aria-labelledby={`tile-${survey.id}`}
    >
      <SurveyCover seed={survey.id} cover={survey.cover} className="w-28 shrink-0 sm:h-36 sm:w-auto">
        <div className="absolute top-2 left-1.5 max-sm:*:gap-1 max-sm:*:px-2 max-sm:*:text-[0.6875rem] sm:top-3 sm:left-3">
          <GlassStatusPill status={survey.status} />
        </div>
      </SurveyCover>
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-3 sm:gap-2 sm:p-4">
        <h3
          id={`tile-${survey.id}`}
          className="line-clamp-3 font-display text-sm leading-snug font-semibold wrap-anywhere sm:line-clamp-none sm:text-base"
        >
          <Link to={`/surveys/${survey.id}`} className="after:absolute after:inset-0 group-hover:underline">
            {survey.title}
          </Link>
        </h3>
        <p className="text-xs text-white/70">
          {survey.organization_detail.name}
          {range && ` · ${range}`}
        </p>
        <p className="line-clamp-1 text-xs wrap-anywhere text-white/80 sm:line-clamp-2 sm:text-sm">
          {survey.description}
        </p>
        <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-1 text-xs sm:gap-2 sm:pt-2">
          <span className="rounded-lg bg-white/10 px-2 py-0.5 text-white/85 sm:rounded-full sm:px-2.5 sm:py-1">
            {survey.eligibility.label}
          </span>
          {p && p !== "NOT_PARTICIPATED" && (
            <span
              className={cn(
                "rounded-full px-2.5 py-1 font-medium",
                p === "SUBMITTED" ? "bg-leaf-500/25 text-leaf-300" : "bg-white/10 text-white/85",
              )}
            >
              {PARTICIPATION_LABEL[p]}
            </span>
          )}
        </div>
      </div>
    </article>
  );
}
