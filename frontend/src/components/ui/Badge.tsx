import { CalendarClock, CircleDot, Lock, PencilLine, Radio, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import type { SurveyStatus } from "@/api/types";
import { STATUS_LABEL, cn } from "@/lib/format";

type Tone = "green" | "gray" | "amber" | "blue" | "red" | "violet";
const tones: Record<Tone, string> = {
  green: "bg-emerald-50 text-emerald-800 ring-emerald-600/25",
  gray: "bg-mist-100 text-ink-700 ring-ink-500/20",
  amber: "bg-amber-50 text-amber-900 ring-amber-600/30",
  blue: "bg-sky-50 text-sky-900 ring-sky-600/25",
  red: "bg-red-50 text-red-800 ring-red-600/25",
  violet: "bg-violet-50 text-violet-900 ring-violet-600/25",
};

export function Badge({
  tone = "gray",
  icon,
  children,
  className,
}: {
  tone?: Tone;
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        tones[tone],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  );
}

const statusTone: Record<SurveyStatus, Tone> = {
  DRAFT: "gray",
  SCHEDULED: "blue",
  ACTIVE: "green",
  CLOSED: "violet",
  REMOVED: "red",
};
const statusIcon: Record<SurveyStatus, ReactNode> = {
  DRAFT: <PencilLine aria-hidden className="size-3" />,
  SCHEDULED: <CalendarClock aria-hidden className="size-3" />,
  ACTIVE: <Radio aria-hidden className="size-3" />,
  CLOSED: <Lock aria-hidden className="size-3" />,
  REMOVED: <Trash2 aria-hidden className="size-3" />,
};

/** Survey state with icon + text (never colour alone). */
export function StatusBadge({ status }: { status: SurveyStatus }) {
  return (
    <Badge tone={statusTone[status]} icon={statusIcon[status]}>
      {STATUS_LABEL[status]}
    </Badge>
  );
}

/** The glass pill used on carousel cards ("● Live Survey"). */
export function GlassStatusPill({ status }: { status: SurveyStatus }) {
  const label =
    status === "ACTIVE"
      ? "Live Survey"
      : status === "SCHEDULED"
        ? "Opens soon"
        : status === "CLOSED"
          ? "Closed"
          : STATUS_LABEL[status];
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-forest-950/75 px-3 py-1 text-xs font-semibold whitespace-nowrap text-white ring-1 ring-white/15 backdrop-blur">
      {status === "ACTIVE" ? (
        <span aria-hidden className="size-2.5 rounded-full bg-leaf-400 shadow-[0_0_8px] shadow-leaf-400" />
      ) : (
        <CircleDot aria-hidden className="size-3 text-white/70" />
      )}
      {label}
    </span>
  );
}
