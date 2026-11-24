import { useState } from "react";

import { safeApiUrl } from "@/api/client";
import type { Cover } from "@/api/types";
import { LogoMark } from "@/components/brand/Logo";
import { cn } from "@/lib/format";

/**
 * The survey cover, fetched from the access-checked API endpoint, or the elegant gradient
 * card when there is none (or it fails to load).
 */
/** A stable 0-2 pick from the survey id, so the same survey always gets the same fallback. */
export function coverVariant(seed: string | undefined): number {
  let h = 0;
  for (const ch of seed ?? "") h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h % 3;
}

export function SurveyCover({
  cover,
  className,
  children,
  seed,
}: {
  cover: Cover | null | undefined;
  className?: string;
  children?: React.ReactNode;
  /** Survey id: picks one of the branded fallback variants when there is no image. */
  seed?: string;
}) {
  const [failed, setFailed] = useState(false);
  const src = failed ? null : safeApiUrl(cover?.url);
  return (
    <div className={cn("relative overflow-hidden", className)}>
      {src ? (
        <img
          src={src}
          alt={cover?.alt_text || ""}
          className="absolute inset-0 size-full object-cover"
          loading="lazy"
          decoding="async"
          referrerPolicy="same-origin"
          onError={() => setFailed(true)}
        />
      ) : (
        <div
          aria-hidden
          data-testid="cover-fallback"
          data-variant={coverVariant(seed)}
          className={cn(
            "gradient-cover absolute inset-0 overflow-hidden",
            `gradient-cover-${coverVariant(seed)}`,
          )}
        >
          <LogoMark className="absolute top-1/2 left-1/2 size-28 -translate-x-1/2 -translate-y-[62%] text-white/30" />
        </div>
      )}
      <div
        aria-hidden
        className="absolute inset-0 bg-gradient-to-t from-forest-950/90 via-forest-950/25 to-transparent"
      />
      {children}
    </div>
  );
}
