/**
 * The greeting's waving hand: waves once when the greeting first appears, and again on
 * hover (mouse), tap or keyboard activation. Idle otherwise; a wave in progress is never
 * restarted, and re-renders do not replay it (state lives in this instance). Under
 * prefers-reduced-motion it stays still. Pure CSS animation of a lucide icon; the rotation
 * pivots near the wrist and changes no layout.
 */
import { Hand } from "lucide-react";
import { useEffect, useState } from "react";

import { cn } from "@/lib/format";

/** Matches `.greeting-wave` in index.css. */
export const WAVE_MS = 1000;

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function WavingHand({ className }: { className?: string }) {
  const [waving, setWaving] = useState(() => !prefersReducedMotion());
  useEffect(() => {
    if (!waving) return;
    const t = setTimeout(() => setWaving(false), WAVE_MS);
    return () => clearTimeout(t);
  }, [waving]);
  const wave = () => {
    if (!waving && !prefersReducedMotion()) setWaving(true);
  };
  return (
    <button
      type="button"
      aria-label="Wave hello"
      onClick={wave}
      onPointerEnter={(e) => e.pointerType === "mouse" && wave()}
      className={cn(
        "inline-flex size-[1.15em] shrink-0 items-center justify-center rounded-full align-middle text-leaf-400",
        className,
      )}
    >
      <Hand
        aria-hidden
        data-waving={waving ? "true" : undefined}
        className={cn("size-full origin-[65%_90%]", waving && "greeting-wave")}
      />
    </button>
  );
}
