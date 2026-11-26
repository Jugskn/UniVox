import { QueryClientContext } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import { useContext, type ReactNode } from "react";

import { errorMessage, isTransient } from "@/api/errors";
import { resetRecovery, useRecovering } from "@/api/recovery";
import { cn } from "@/lib/format";

export function Spinner({ label = "Loading", className }: { label?: string; className?: string }) {
  return (
    <span role="status" className={cn("inline-flex items-center gap-2", className)}>
      <Loader2 aria-hidden className="size-5 animate-spin" />
      <span className="sr-only">{label}</span>
    </span>
  );
}

export function PageLoader({ label = "Loading" }: { label?: string }) {
  const recovering = useRecovering();
  return (
    <div
      className="flex min-h-[40vh] flex-col items-center justify-center gap-2 text-center text-current opacity-80"
      role="status"
    >
      <span className="flex items-center gap-3">
        <Loader2 aria-hidden className="size-6 animate-spin" />
        <span>{recovering ? "Getting UniVox ready…" : `${label}…`}</span>
      </span>
      {recovering && (
        <span className="max-w-xs text-sm">The server is waking up; this will load on its own.</span>
      )}
    </div>
  );
}

type Tone = "info" | "success" | "warning" | "error";
const toneStyles: Record<Tone, { box: string; icon: ReactNode }> = {
  info: {
    box: "border-sky-300 bg-sky-50 text-sky-950",
    icon: <Info aria-hidden className="size-5 shrink-0" />,
  },
  success: {
    box: "border-emerald-300 bg-emerald-50 text-emerald-950",
    icon: <CheckCircle2 aria-hidden className="size-5 shrink-0" />,
  },
  warning: {
    box: "border-amber-300 bg-amber-50 text-amber-950",
    icon: <AlertTriangle aria-hidden className="size-5 shrink-0" />,
  },
  error: {
    box: "border-red-300 bg-red-50 text-red-950",
    icon: <XCircle aria-hidden className="size-5 shrink-0" />,
  },
};
const darkToneStyles: Record<Tone, string> = {
  info: "border-sky-300/40 bg-sky-400/10 text-sky-50",
  success: "border-leaf-400/50 bg-leaf-500/15 text-leaf-300",
  warning: "border-amber-300/50 bg-amber-400/10 text-amber-100",
  error: "border-red-300/50 bg-red-500/15 text-red-100",
};

export function Alert({
  tone = "info",
  title,
  children,
  dark = false,
  className,
  live = false,
}: {
  tone?: Tone;
  title?: string;
  children?: ReactNode;
  dark?: boolean;
  className?: string;
  live?: boolean;
}) {
  const role = live ? (tone === "error" ? "alert" : "status") : undefined;
  return (
    <div
      role={role}
      className={cn(
        "flex gap-3 rounded-xl border px-4 py-3 text-sm",
        dark ? darkToneStyles[tone] : toneStyles[tone].box,
        className,
      )}
    >
      {toneStyles[tone].icon}
      <div className="min-w-0 space-y-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="leading-relaxed">{children}</div>}
      </div>
    </div>
  );
}

export function ErrorState({
  error,
  title = "We couldn't load this",
  onRetry,
  dark,
}: {
  error: unknown;
  title?: string;
  onRetry?: () => void;
  dark?: boolean;
}) {
  const client = useContext(QueryClientContext);
  // A temporary outage always gets a manual retry: the failed reads on screen, refetched once.
  const retry =
    onRetry ??
    (isTransient(error) && client
      ? () => void client.refetchQueries({ type: "active", predicate: (q) => q.state.status === "error" })
      : undefined);
  return (
    <Alert tone="error" title={title} dark={dark} live>
      <p>{errorMessage(error)}</p>
      {retry && (
        <button
          type="button"
          onClick={() => {
            resetRecovery();
            retry();
          }}
          className="mt-1 font-semibold underline underline-offset-2"
        >
          Try again
        </button>
      )}
    </Alert>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  action,
  dark,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  dark?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center gap-3 rounded-2xl border border-dashed px-6 py-12 text-center",
        dark ? "border-white/20 text-white/85" : "border-mist-200 text-ink-700",
      )}
    >
      {icon && <div className={dark ? "text-leaf-400" : "text-leaf-700"}>{icon}</div>}
      <p className={cn("font-display text-lg font-semibold", dark ? "text-white" : "text-ink-900")}>
        {title}
      </p>
      {children && <div className="max-w-md text-sm">{children}</div>}
      {action}
    </div>
  );
}
