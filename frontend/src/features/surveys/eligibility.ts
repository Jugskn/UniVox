/**
 * Plain-language participation states, derived only from what the backend returns
 * (viewer_eligibility, viewer_participation, participation). Never computed locally from
 * membership attributes.
 */
import type { Participation, PublicSurvey, ViewerEligibility } from "@/api/types";

export type ParticipationView =
  | { kind: "sign-in"; title: string; detail: string }
  | { kind: "membership-required"; title: string; detail: string }
  | { kind: "ineligible"; title: string; detail: string; reasons: string[] }
  | { kind: "not-open"; title: string; detail: string }
  | { kind: "closed"; title: string; detail: string }
  | { kind: "removed"; title: string; detail: string }
  | { kind: "can-answer"; title: string; detail: string }
  | { kind: "submitted"; title: string; detail: string; canRevise: boolean; canWithdraw: boolean }
  | { kind: "withdrawn"; title: string; detail: string }
  | { kind: "recorded"; title: string; detail: string };

const STATE_REASON: Record<
  string,
  { kind: "not-open" | "closed" | "removed"; title: string; detail: string }
> = {
  not_open_yet: {
    kind: "not-open",
    title: "Not open yet",
    detail: "This survey has not opened yet. Check back when it starts.",
  },
  closed: { kind: "closed", title: "Survey closed", detail: "This survey no longer accepts responses." },
  removed: {
    kind: "removed",
    title: "Removed",
    detail: "An administrator removed this survey. It no longer accepts responses.",
  },
  not_published: { kind: "not-open", title: "Not published", detail: "This survey is not published." },
};

export function participationView(
  eligibility: ViewerEligibility,
  participation: Participation | null | undefined,
  isSignedIn: boolean,
): ParticipationView {
  if (participation) {
    if (participation.status === "SUBMITTED") {
      return {
        kind: "submitted",
        title: "You have answered this survey",
        detail: participation.can_revise
          ? "You can review and revise your answers while the survey is open."
          : participation.allow_response_revision
            ? "Revisions are closed for you now."
            : "This survey does not allow revisions.",
        canRevise: participation.can_revise,
        canWithdraw: participation.can_withdraw,
      };
    }
    if (participation.status === "WITHDRAWN") {
      return {
        kind: "withdrawn",
        title: "You withdrew your response",
        detail: "Your answers were removed from the results. You cannot answer this survey again.",
      };
    }
    if (participation.status === "RECORDED") {
      return {
        kind: "recorded",
        title: "Participation on record",
        detail:
          "Your participation is recorded, but no answers are linked to your account any more (for example after withdrawing a closed survey, or after the 30-day retention period).",
      };
    }
  }
  if (!isSignedIn || eligibility.status === "AUTHENTICATION_REQUIRED") {
    return {
      kind: "sign-in",
      title: "Sign in to take part",
      detail: "Sign in with your @cmu.edu.ph account to check whether you can answer.",
    };
  }
  if (eligibility.status === "MEMBERSHIP_REQUIRED") {
    return {
      kind: "membership-required",
      title: "University membership required",
      detail:
        "Your account is not linked to an active membership record. Contact the UniVox administrators if this is wrong.",
    };
  }
  if (eligibility.status === "INELIGIBLE") {
    return {
      kind: "ineligible",
      title: "Not eligible",
      detail: "This survey is for a different group of members.",
      reasons: eligibility.reasons.map((r) => r.message),
    };
  }
  if (!eligibility.accepting_responses) {
    const reason = eligibility.state_reason?.code ?? "closed";
    return (
      STATE_REASON[reason] ?? {
        kind: "closed",
        title: "Not accepting responses",
        detail: eligibility.state_reason?.message ?? "",
      }
    );
  }
  return {
    kind: "can-answer",
    title: "You can answer this survey",
    detail: "Your answers are anonymous to the organizers.",
  };
}

/** Short call to action for a survey card. */
export function cardAction(survey: PublicSurvey): string {
  const p = survey.viewer_participation;
  if (p === "SUBMITTED")
    return survey.allow_response_revision && survey.accepting_responses
      ? "Review your answers"
      : "View survey";
  if (survey.viewer_eligibility.can_participate && (p === null || p === "NOT_PARTICIPATED"))
    return "Answer survey";
  if (survey.status === "CLOSED") return "View results";
  return "View survey";
}
