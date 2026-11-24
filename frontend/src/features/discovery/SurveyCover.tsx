import { useState } from "react";

import { safeApiUrl } from "@/api/client";
import type { Cover } from "@/api/types";
import { LogoMark } from "@/components/brand/Logo";
import { cn } from "@/lib/format";

/**
 * The survey cover, fetched from the access-checked API endpoint, or the elegant gradient
 * card when there is none (or it fails to load).
 */
export function SurveyCover({
  cover,
  className,
  children,
}: {
  cover: Cover | null | undefined;
  className?: string;
  children?: React.ReactNode;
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
        <div aria-hidden className="gradient-cover absolute inset-0 flex items-center justify-center">
          <LogoMark className="size-16 text-white/15" />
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
