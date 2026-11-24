import type { ParticipationStatus, SurveyStatus } from "@/api/types";

export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

const dateFmt = new Intl.DateTimeFormat("en-PH", { month: "short", day: "numeric", year: "numeric" });
const shortFmt = new Intl.DateTimeFormat("en-PH", { month: "short", day: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-PH", {
  month: "short",
  day: "numeric",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

function parse(value: string | null | undefined): Date | null {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatDate(value: string | null | undefined): string {
  const d = parse(value);
  return d ? dateFmt.format(d) : "—";
}

export function formatDateTime(value: string | null | undefined): string {
  const d = parse(value);
  return d ? dateTimeFmt.format(d) : "—";
}

/** "Nov 20 – Nov 27", as on the reference cards. */
export function formatRange(start: string | null | undefined, end: string | null | undefined): string | null {
  const s = parse(start);
  const e = parse(end);
  if (s && e) return `${shortFmt.format(s)} – ${shortFmt.format(e)}`;
  if (s) return `From ${shortFmt.format(s)}`;
  if (e) return `Until ${shortFmt.format(e)}`;
  return null;
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-PH").format(n);
}

export function formatPercent(p: number): string {
  return `${p.toFixed(1)}%`;
}

export const STATUS_LABEL: Record<SurveyStatus, string> = {
  DRAFT: "Draft",
  SCHEDULED: "Scheduled",
  ACTIVE: "Live",
  CLOSED: "Closed",
  REMOVED: "Removed",
};

export const PARTICIPATION_LABEL: Record<ParticipationStatus, string> = {
  NOT_PARTICIPATED: "Not answered",
  SUBMITTED: "Answered",
  WITHDRAWN: "Withdrawn",
  RECORDED: "Participation recorded",
};

export const TIMING_LABEL: Record<string, string> = {
  LIVE: "Live results",
  AFTER_PARTICIPATION: "After participation",
  AFTER_CLOSING: "After closing",
};

export const TIMING_DESCRIPTION: Record<string, string> = {
  LIVE: "Results update live while the survey is open.",
  AFTER_PARTICIPATION: "Results are shown to people after they submit their own answers.",
  AFTER_CLOSING: "Results are shown once the survey closes.",
};

export const AUDIENCE_LABEL: Record<string, string> = {
  EVERYONE: "Everyone",
  ELIGIBLE_MEMBERS: "Eligible members",
  CREATORS_AND_ADMINS: "Organizers and administrators only",
};

export const LANGUAGE_LABEL: Record<string, string> = { en: "English", fil: "Filipino", ceb: "Cebuano" };

export const QUESTION_TYPE_LABEL: Record<string, string> = {
  SINGLE_CHOICE: "Single choice",
  MULTIPLE_CHOICE: "Multiple choice",
  RATING: "Rating (1–5)",
  SHORT_TEXT: "Short text",
  LONG_TEXT: "Long text",
};

export function initials(name: string | null | undefined): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0]![0]! + (parts.length > 1 ? parts[parts.length - 1]![0]! : "")).toUpperCase();
}

/** Random key for Idempotency-Key headers: [A-Za-z0-9_-], 8–128 characters. */
export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `k${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
}
