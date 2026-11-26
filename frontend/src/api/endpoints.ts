/**
 * Typed wrappers for every endpoint the frontend uses. Paths follow docs/API.md exactly:
 * `auth/*` and `health/*` have no trailing slash; router resources end with `/`.
 */
import { api, type Page, type Query } from "./client";
import type {
  AccreditationRequest,
  AdminAccreditationRequest,
  AdminOrganization,
  AdminParticipation,
  AdminSurvey,
  AdminUser,
  AnswerInput,
  AttemptSummary,
  AuditEvent,
  College,
  CreatorQuestion,
  CreatorSurvey,
  GeneratedSurvey,
  CreatorTextItem,
  ImportResult,
  MembershipStats,
  MaintenanceRun,
  Me,
  MembershipRecord,
  ModerationItem,
  Organization,
  OwnSubmission,
  Participation,
  PreviewDocument,
  PublicSurvey,
  PublicSurveyDetail,
  Readiness,
  Representative,
  ResultsDocument,
  SurveyLanguage,
  SurveyRemoval,
  TeamMember,
  ViewerEligibility,
  WithdrawResult,
} from "./types";

const enc = encodeURIComponent;
type Signal = { signal?: AbortSignal };

// --- Authentication and account ----------------------------------------------------------
export const authApi = {
  me: (o: Signal = {}) => api<Me>("/auth/me", o),
  updateMe: (display_name: string) => api<Me>("/auth/me", { method: "PATCH", body: { display_name } }),
  login: (email: string, password: string) =>
    api<Me>("/auth/login", { method: "POST", body: { email, password } }),
  logout: () => api<void>("/auth/logout", { method: "POST" }),
  registerRequestOtp: (email: string) =>
    api<{ detail?: string }>("/auth/register/request-otp", { method: "POST", body: { email } }),
  registerVerifyOtp: (email: string, code: string) =>
    api<{ ticket: string; expires_in_seconds: number }>("/auth/register/verify-otp", {
      method: "POST",
      body: { email, code },
    }),
  registerComplete: (ticket: string, password: string, display_name?: string) =>
    api<Me>("/auth/register/complete", {
      method: "POST",
      body: display_name ? { ticket, password, display_name } : { ticket, password },
    }),
  recoveryRequestOtp: (email: string) =>
    api<{ detail?: string }>("/auth/password-recovery/request-otp", { method: "POST", body: { email } }),
  recoveryVerifyOtp: (email: string, code: string) =>
    api<{ ticket: string; expires_in_seconds: number }>("/auth/password-recovery/verify-otp", {
      method: "POST",
      body: { email, code },
    }),
  recoveryComplete: (ticket: string, password: string) =>
    api<unknown>("/auth/password-recovery/complete", { method: "POST", body: { ticket, password } }),
  withdrawAccount: (password: string) =>
    api<void>("/auth/withdraw", { method: "POST", body: { password, confirm: "WITHDRAW" } }),
};

// --- Public discovery and participation ---------------------------------------------------
export const surveysApi = {
  list: (query: Query, o: Signal = {}) => api<Page<PublicSurvey>>("/surveys/", { query, ...o }),
  detail: (id: string, o: Signal = {}) => api<PublicSurveyDetail>(`/surveys/${enc(id)}/`, o),
  eligibility: (id: string) => api<ViewerEligibility>(`/surveys/${enc(id)}/eligibility/`),
  participation: (id: string) => api<Participation>(`/surveys/${enc(id)}/participation/`),
  ownResponse: (id: string) => api<OwnSubmission>(`/surveys/${enc(id)}/response/`),
  submit: (id: string, answers: AnswerInput[], idempotencyKey: string) =>
    api<OwnSubmission>(`/surveys/${enc(id)}/response/`, {
      method: "POST",
      body: { answers },
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  revise: (id: string, answers: AnswerInput[]) =>
    api<OwnSubmission>(`/surveys/${enc(id)}/response/`, { method: "PUT", body: { answers } }),
  withdraw: (id: string, confirm: string) =>
    api<WithdrawResult>(`/surveys/${enc(id)}/response/withdraw/`, { method: "POST", body: { confirm } }),
  results: (id: string, o: Signal = {}) => api<ResultsDocument>(`/surveys/${enc(id)}/results/`, o),
  textResponses: (id: string, question: string, page = 1, o: Signal = {}) =>
    api<Page<{ text: string }>>(`/surveys/${enc(id)}/text-responses/`, {
      query: { question, page, page_size: 20 },
      ...o,
    }),
};

// --- Organizations (members) ---------------------------------------------------------------
export const orgApi = {
  list: (query: Query = {}) => api<Page<Organization>>("/organizations/", { query }),
  detail: (id: string) => api<Organization>(`/organizations/${enc(id)}/`),
  team: (id: string) => api<Page<TeamMember> | TeamMember[]>(`/organizations/${enc(id)}/representatives/`),
  myRequests: (query: Query = {}) => api<Page<AccreditationRequest>>("/accreditation-requests/", { query }),
  createRequest: (body: {
    proposed_name: string;
    proposed_acronym?: string;
    description?: string;
    reference_number: string;
  }) => api<AccreditationRequest>("/accreditation-requests/", { method: "POST", body }),
  withdrawRequest: (id: string) =>
    api<AccreditationRequest>(`/accreditation-requests/${enc(id)}/withdraw/`, { method: "POST" }),
};

export const collegesApi = {
  /** Active colleges (code and name) for the builder eligibility picker. Active creators only. */
  list: () => api<{ code: string; name: string }[]>("/creator/colleges/"),
};

// --- Creator workspace ------------------------------------------------------------------------
const cs = (id: string) => `/creator/surveys/${enc(id)}`;
export const creatorApi = {
  list: (query: Query = {}, o: Signal = {}) => api<Page<CreatorSurvey>>("/creator/surveys/", { query, ...o }),
  get: (id: string) => api<CreatorSurvey>(`${cs(id)}/`),
  create: (body: Partial<CreatorSurvey> & { organization: string; title: string }) =>
    api<CreatorSurvey>("/creator/surveys/", { method: "POST", body }),
  update: (id: string, body: Partial<CreatorSurvey>) =>
    api<CreatorSurvey>(`${cs(id)}/`, { method: "PATCH", body }),
  remove: (id: string) => api<void>(`${cs(id)}/`, { method: "DELETE" }),
  readiness: (id: string) => api<Readiness>(`${cs(id)}/readiness/`),
  preview: (id: string) => api<PreviewDocument>(`${cs(id)}/preview/`),
  publish: (id: string) => api<CreatorSurvey>(`${cs(id)}/publish/`, { method: "POST" }),
  unschedule: (id: string) => api<CreatorSurvey>(`${cs(id)}/unschedule/`, { method: "POST" }),
  close: (id: string) => api<CreatorSurvey>(`${cs(id)}/close/`, { method: "POST" }),
  uploadCover: (id: string, file: File, altText?: string) => {
    const form = new FormData();
    form.append("image", file);
    if (altText) form.append("alt_text", altText);
    return api<CreatorSurvey>(`${cs(id)}/cover/`, { method: "PUT", form });
  },
  deleteCover: (id: string) => api<void>(`${cs(id)}/cover/`, { method: "DELETE" }),
  questions: (id: string) => api<CreatorQuestion[] | Page<CreatorQuestion>>(`${cs(id)}/questions/`),
  addQuestion: (id: string, body: Partial<CreatorQuestion>) =>
    api<CreatorQuestion>(`${cs(id)}/questions/`, { method: "POST", body }),
  updateQuestion: (id: string, qid: string, body: Partial<CreatorQuestion>) =>
    api<CreatorQuestion>(`${cs(id)}/questions/${enc(qid)}/`, { method: "PATCH", body }),
  deleteQuestion: (id: string, qid: string) =>
    api<void>(`${cs(id)}/questions/${enc(qid)}/`, { method: "DELETE" }),
  reorder: (id: string, question_ids: string[]) =>
    api<unknown>(`${cs(id)}/questions/reorder/`, { method: "POST", body: { question_ids } }),
  results: (id: string, o: Signal = {}) => api<ResultsDocument>(`${cs(id)}/results/`, o),
  textResponses: (id: string, question: string, page = 1, o: Signal = {}) =>
    api<Page<CreatorTextItem>>(`${cs(id)}/text-responses/`, {
      query: { question, page, page_size: 20 },
      ...o,
    }),
};

/** GENES: returns an unsaved AI draft; nothing is created until the creator accepts it. */
export const genesApi = {
  generate: (body: {
    organization: string;
    prompt: string;
    question_count: number;
    language: SurveyLanguage;
    audience: string;
  }) => api<GeneratedSurvey>("/creator/surveys/generate/", { method: "POST", body }),
};

// --- Administration ---------------------------------------------------------------------------
const ad = "/admin";
export const adminApi = {
  surveys: (query: Query = {}) => api<Page<AdminSurvey>>(`${ad}/surveys/`, { query }),
  survey: (id: string) => api<AdminSurvey>(`${ad}/surveys/${enc(id)}/`),
  removeSurvey: (id: string, reason_category: string, note: string) =>
    api<AdminSurvey>(`${ad}/surveys/${enc(id)}/remove/`, { method: "POST", body: { reason_category, note } }),
  closeSurvey: (id: string) => api<AdminSurvey>(`${ad}/surveys/${enc(id)}/close/`, { method: "POST" }),
  surveyResults: (id: string, o: Signal = {}) => api<ResultsDocument>(`${ad}/surveys/${enc(id)}/results/`, o),
  surveyParticipation: (id: string) => api<AdminParticipation>(`${ad}/surveys/${enc(id)}/participation/`),
  participationStats: (query: Query = {}) =>
    api<Page<AdminParticipation & { survey_title?: string }>>(`${ad}/participation-stats/`, { query }),
  submissionAttempts: (query: Query = {}) => api<AttemptSummary>(`${ad}/submission-attempts/`, { query }),
  removals: (query: Query = {}) => api<Page<SurveyRemoval>>(`${ad}/survey-removals/`, { query }),

  moderation: (query: Query = {}) => api<Page<ModerationItem>>(`${ad}/text-moderation/`, { query }),
  moderationItem: (id: string) => api<ModerationItem>(`${ad}/text-moderation/${enc(id)}/`),
  approveText: (
    id: string,
    body: {
      public_text: string;
      confirm_deidentified: boolean;
      acknowledge_findings?: boolean;
      note?: string;
    },
  ) => api<ModerationItem>(`${ad}/text-moderation/${enc(id)}/approve/`, { method: "POST", body }),
  rejectText: (id: string, reason: string, note?: string) =>
    api<ModerationItem>(`${ad}/text-moderation/${enc(id)}/reject/`, {
      method: "POST",
      body: note ? { reason, note } : { reason },
    }),

  colleges: (query: Query = {}) => api<Page<College>>(`${ad}/colleges/`, { query }),
  createCollege: (body: { code: string; name: string; is_active?: boolean }) =>
    api<College>(`${ad}/colleges/`, { method: "POST", body }),
  updateCollege: (id: number, body: Partial<College>) =>
    api<College>(`${ad}/colleges/${id}/`, { method: "PATCH", body }),
  deleteCollege: (id: number) => api<void>(`${ad}/colleges/${id}/`, { method: "DELETE" }),

  memberships: (query: Query = {}) => api<Page<MembershipRecord>>(`${ad}/memberships/`, { query }),
  createMembership: (body: Partial<MembershipRecord>) =>
    api<MembershipRecord>(`${ad}/memberships/`, { method: "POST", body }),
  updateMembership: (id: string, body: Partial<MembershipRecord>) =>
    api<MembershipRecord>(`${ad}/memberships/${enc(id)}/`, { method: "PATCH", body }),
  deleteMembership: (id: string) => api<void>(`${ad}/memberships/${enc(id)}/`, { method: "DELETE" }),
  importMemberships: (
    file: File,
    {
      dryRun,
      applyUpdates = false,
      expectedSha256,
    }: { dryRun: boolean; applyUpdates?: boolean; expectedSha256?: string },
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", dryRun ? "true" : "false");
    form.append("apply_updates", applyUpdates ? "true" : "false");
    if (expectedSha256) form.append("expected_sha256", expectedSha256);
    return api<ImportResult>(`${ad}/memberships/import/`, { method: "POST", form });
  },
  membershipStats: () => api<MembershipStats>(`${ad}/memberships/stats/`),
  membershipTemplate: () =>
    api<string>(`${ad}/memberships/import-template/`, { headers: { Accept: "text/csv" } }),

  users: (query: Query = {}) => api<Page<AdminUser>>(`${ad}/users/`, { query }),
  grantAdmin: (id: string, reason: string) =>
    api<AdminUser>(`${ad}/users/${enc(id)}/grant-administrator/`, { method: "POST", body: { reason } }),
  revokeAdmin: (id: string, reason: string) =>
    api<AdminUser>(`${ad}/users/${enc(id)}/revoke-administrator/`, { method: "POST", body: { reason } }),

  accreditationRequests: (query: Query = {}) =>
    api<Page<AdminAccreditationRequest>>(`${ad}/accreditation-requests/`, { query }),
  approveRequest: (id: string, reason: string) =>
    api<AdminAccreditationRequest>(`${ad}/accreditation-requests/${enc(id)}/approve/`, {
      method: "POST",
      body: { reason },
    }),
  rejectRequest: (id: string, reason: string) =>
    api<AdminAccreditationRequest>(`${ad}/accreditation-requests/${enc(id)}/reject/`, {
      method: "POST",
      body: { reason },
    }),

  organizations: (query: Query = {}) => api<Page<AdminOrganization>>(`${ad}/organizations/`, { query }),
  organization: (id: string) => api<AdminOrganization>(`${ad}/organizations/${enc(id)}/`),
  updateOrganization: (id: string, body: Partial<AdminOrganization>) =>
    api<AdminOrganization>(`${ad}/organizations/${enc(id)}/`, { method: "PATCH", body }),
  revokeOrganization: (id: string, reason: string) =>
    api<AdminOrganization>(`${ad}/organizations/${enc(id)}/revoke-accreditation/`, {
      method: "POST",
      body: { reason },
    }),
  orgRepresentatives: (id: string) =>
    api<Page<Representative> | Representative[]>(`${ad}/organizations/${enc(id)}/representatives/`),
  assignCreator: (orgId: string, user: string, reason: string) =>
    api<Representative>(`${ad}/organizations/${enc(orgId)}/representatives/`, {
      method: "POST",
      body: { user, reason },
    }),
  representatives: (query: Query = {}) => api<Page<Representative>>(`${ad}/representatives/`, { query }),
  endRepresentative: (id: string, reason: string) =>
    api<Representative>(`${ad}/representatives/${enc(id)}/end/`, { method: "POST", body: { reason } }),

  auditEvents: (query: Query = {}) => api<Page<AuditEvent>>(`${ad}/audit-events/`, { query }),
  maintenanceRuns: (query: Query = {}) => api<Page<MaintenanceRun>>(`${ad}/maintenance-runs/`, { query }),
};

/** Some list endpoints (questions, representatives) are not paginated; accept both shapes. */
export function asList<T>(value: Page<T> | T[] | undefined): T[] {
  if (!value) return [];
  return Array.isArray(value) ? value : value.results;
}
