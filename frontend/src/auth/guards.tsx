/**
 * Route guards. A usability feature only: the API authorizes every request itself.
 */
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { PageLoader } from "@/components/ui/Feedback";
import { useAuth } from "./AuthProvider";

type Need = "signed-in" | "creator" | "admin";

export function RequireAuth({ need = "signed-in", children }: { need?: Need; children: ReactNode }) {
  const { me, loading, isCreator, isAdmin } = useAuth();
  const location = useLocation();
  if (loading) return <PageLoader label="Checking your session" />;
  if (!me) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  if (need === "creator" && !isCreator) return <Navigate to="/forbidden" replace state={{ need }} />;
  if (need === "admin" && !isAdmin) return <Navigate to="/forbidden" replace state={{ need }} />;
  return <>{children}</>;
}

/** Only an in-app relative path is accepted as a post-login destination (no open redirect). */
export function safeNext(raw: string | null): string {
  if (!raw) return "/";
  try {
    const decoded = decodeURIComponent(raw);
    if (!decoded.startsWith("/") || decoded.startsWith("//") || decoded.startsWith("/\\")) return "/";
    return decoded;
  } catch {
    return "/";
  }
}

/** Where a person lands after signing in. Participants land on the carousel (CLAUDE.md). */
export function homeFor(roles: string[]): string {
  if (roles.includes("ADMINISTRATOR")) return "/admin";
  if (roles.includes("SURVEY_CREATOR")) return "/creator";
  return "/";
}
