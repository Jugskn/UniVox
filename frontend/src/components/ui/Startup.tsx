/**
 * Branded start-up screen shown while the session check waits for the backend (D-048).
 * A fast backend never shows the wake-up copy: it appears only after a failed attempt or
 * a slow first answer. After the retry window it keeps checking on its own for a while
 * (`api/resume.ts`, D-053) and says so; Try again is always offered.
 */
import { Loader2, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";

import { isTransient } from "@/api/errors";
import { useResuming } from "@/api/resume";
import { LogoMark } from "@/components/brand/Logo";
import { buttonClass } from "@/components/ui/Button";

const SLOW_AFTER_MS = 2_500;

function useSlow(active: boolean): boolean {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!active) return;
    const t = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(t);
  }, [active]);
  return active && slow;
}

export function StartupScreen({
  waking = false,
  failed = false,
  error,
  onRetry,
}: {
  /** At least one attempt has already failed for a transient reason. */
  waking?: boolean;
  failed?: boolean;
  error?: unknown;
  onRetry?: () => void;
}) {
  const slow = useSlow(!failed);
  const resuming = useResuming();
  const showWaking = !failed && (waking || slow);

  return (
    <div className="campus-backdrop flex min-h-dvh items-center justify-center px-4">
      <div className="w-full max-w-sm rounded-3xl border border-white/15 bg-forest-950/55 px-6 py-8 text-center shadow-2xl backdrop-blur-md">
        <LogoMark className="mx-auto size-12 text-leaf-400" />
        {failed ? (
          <div role="alert">
            <h1 className="mt-4 font-display text-xl font-semibold">
              {isTransient(error) ? "UniVox is taking longer than usual" : "We couldn't load UniVox"}
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-white/75">
              {!isTransient(error)
                ? "Something went wrong while starting up. Please try again."
                : resuming
                  ? "Services can take a little longer to start after a period of inactivity. We'll keep checking and continue automatically, or you can try again now."
                  : "The server didn't respond in time. Check your connection, then try again."}
            </p>
            {onRetry && (
              <button type="button" onClick={onRetry} className={buttonClass("primary", "md", "mt-5")}>
                <RefreshCw aria-hidden className="size-4" />
                Try again
              </button>
            )}
          </div>
        ) : (
          <div role="status" aria-live="polite">
            <Loader2 aria-hidden className="mx-auto mt-4 size-6 animate-spin text-white/80" />
            {showWaking ? (
              <>
                <h1 className="mt-3 font-display text-xl font-semibold">Getting UniVox ready…</h1>
                <p className="mt-2 text-sm leading-relaxed text-white/75">
                  Services may take a moment to become available after a period of inactivity. This page will
                  continue on its own.
                </p>
              </>
            ) : (
              <p className="mt-3 text-sm text-white/70">Loading UniVox…</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
