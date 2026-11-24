/**
 * The reason a survey's results are ALREADY known to be withheld from this viewer (the
 * API's `details.reason` code), or null when that is not known. It uses only fields the
 * survey list returns (`results.timing`, `results.audience`, `viewer_eligibility`,
 * `viewer_participation`) and only avoids requests the API is certain to refuse (403
 * `results_not_available`). It never grants anything: when unsure the answer is null and
 * the API decides, as always.
 *
 * Mirrors `results_access` in apps/surveys/results_policy.py. Creators and administrators
 * are never short-circuited because oversight access depends on organization assignment
 * that the list does not expose.
 */
import type { PublicSurvey } from "@/api/types";

export interface ResultsViewer {
  signedIn: boolean;
  isCreator: boolean;
  isAdmin: boolean;
}

export function resultsKnownDenial(
  survey: Pick<PublicSurvey, "status" | "results" | "viewer_eligibility" | "viewer_participation">,
  viewer: ResultsViewer,
): string | null {
  if (survey.status === "SCHEDULED" || survey.status === "DRAFT") return "not_open";
  if (viewer.isAdmin || viewer.isCreator) return null;
  const { audience, timing } = survey.results;
  if (audience === "CREATORS_AND_ADMINS") return "audience_restricted";
  if (audience === "ELIGIBLE_MEMBERS" && survey.viewer_eligibility.status !== "ELIGIBLE") {
    return "audience_restricted";
  }
  if (timing === "AFTER_CLOSING" && survey.status !== "CLOSED") return "after_closing";
  if (timing === "AFTER_PARTICIPATION") {
    const p = survey.viewer_participation;
    if (!viewer.signedIn || !p || p === "NOT_PARTICIPATED") return "after_participation";
  }
  return null;
}
