/**
 * Frontend types. Most come straight from the generated OpenAPI schema (`schema.d.ts`,
 * regenerate with `npm run gen:api`). Where the schema says only "object", the shape
 * documented in docs/API.md is spelled out here.
 */
import type { components } from "./schema";

type S = components["schemas"];

export type Me = S["Me"];
export type MembershipSummary = S["MembershipSummary"];
export type PublicSurvey = S["PublicSurvey"];
export type PublicSurveyDetail = S["PublicSurveyDetail"];
export type QuestionRead = S["QuestionRead"];
export type OptionRead = S["OptionRead"];
export type ViewerEligibility = S["ViewerEligibility"];
export type Reason = S["Reason"];
export type Cover = S["Cover"];
export type SurveyStatus = S["SurveyStatusEnum"];
export type ParticipationStatus = S["ParticipationStatusEnum"];
export type EligibilityStatus = S["EligibilityStatusEnum"];
export type QuestionType = S["QuestionTypeEnum"];
export type ResultsTiming = S["ResultsTimingEnum"];
export type ResultsAudience = S["ResultsAudienceEnum"];
export type Discoverability = S["DiscoverabilityEnum"];
export type TextVisibility = S["TextResponseVisibilityEnum"];
export type SurveyLanguage = S["SurveyLanguageEnum"];
export type CountBand = S["CountBand"];
export type Organization = S["Organization"];
export type TeamMember = S["TeamMember"];
export type AccreditationRequest = S["AccreditationRequest"];
export type CreatorSurvey = S["CreatorSurvey"];
export type CreatorQuestion = S["Question"];
export type GeneratedSurvey = S["GeneratedSurvey"];
export type GeneratedQuestion = S["GeneratedQuestion"];
export type AdminSurvey = S["AdminSurvey"];
export type ModerationItem = S["ModerationItem"];
export type MembershipRecord = S["MembershipRecord"];
export type College = S["College"];
export type AdminOrganization = S["AdminOrganization"];
export type AdminAccreditationRequest = S["AdminAccreditationRequest"];
export type Representative = S["Representative"];
export type AuditEvent = S["AuditEvent"];
export type MaintenanceRun = S["MaintenanceRun"];
export type AdminUser = S["AdminUser"];
export type SurveyRemoval = S["SurveyRemoval"];
export type ImportResult = S["ImportResult"];
export type MembershipStats = S["MembershipStats"];
export type RemovalCategory = S["RemovalCategoryEnum"];
export type RejectionReason = S["RejectionReasonEnum"];
export type MemberType = S["MemberTypeEnum"];
export type MembershipStatus = S["MembershipStatusEnum"];
export type AdminParticipationRaw = S["AdminParticipation"];
export type AttemptSummaryRaw = S["AttemptSummary"];

export interface Participation {
  survey: string;
  status: ParticipationStatus;
  submitted_at: string | null;
  revised_at: string | null;
  revision_count: number;
  can_submit: boolean;
  can_revise: boolean;
  can_withdraw: boolean;
  allow_response_revision: boolean;
  eligibility: ViewerEligibility;
}

/** One answer in the submission body (docs/API.md, "Submission body"). */
export interface AnswerInput {
  question: string;
  selected_options?: string[] | null;
  rating?: number | null;
  text?: string | null;
}

export interface OwnSubmission {
  survey: string;
  status: string;
  submitted_at: string;
  revised_at: string | null;
  revision_count: number;
  answers: AnswerInput[];
}

export interface WithdrawResult {
  survey: string;
  status: "WITHDRAWN" | "RECORDED";
}

export interface OptionResult {
  id: string;
  label: string;
  count: number;
  percent: number;
}

export interface RatingResult {
  distribution: { value: number; count: number; percent: number }[];
  mean: number | null;
  median: number | null;
  scale: { min: number; max: number };
}

export interface QuestionResult {
  id: string;
  position: number;
  prompt: string;
  question_type: QuestionType;
  is_required: boolean;
  suppressed: boolean;
  answered: number | null;
  options?: OptionResult[];
  rating?: RatingResult;
  text?: { answer_count: number; public_excerpts: number };
  note?: string;
}

export interface ResultsDocument {
  survey: string;
  status: string;
  source: "LIVE" | "FINAL_SNAPSHOT";
  suppressed: boolean;
  respondents: CountBand;
  questions: QuestionResult[];
  methodology_note: string;
  basis_note: string;
  access: { oversight?: boolean; reason?: string };
}

export interface ReadinessItem {
  code: string;
  message: string;
  question?: string;
}

export interface Readiness {
  ready: boolean;
  issues: ReadinessItem[];
  warnings: ReadinessItem[];
}

export interface PreviewDocument {
  survey: Record<string, unknown>;
  questions: QuestionRead[];
  methodology_note: string;
}

export interface CreatorTextItem {
  text: string;
  redacted?: string[];
}

export interface AdminParticipation {
  survey: string;
  status: string;
  respondents: CountBand;
  withdrawn: CountBand;
  revised: CountBand;
  snapshot: Record<string, unknown> | null;
  retention: Record<string, unknown>;
  moderation: Record<string, number>;
}

export interface AttemptSummary {
  since: string;
  by_reason: { survey: string; reason: string; count: number }[];
  top_sources: { source: string; count: number }[];
}

export interface ModerationFinding {
  code: string;
  severity?: string;
  start?: number;
  end?: number;
  [key: string]: unknown;
}
