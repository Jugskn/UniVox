/**
 * Session state (D-021). The server session cookie is the only credential; this provider
 * only mirrors `GET /auth/me`. Whenever the identity or its privileges change (login,
 * logout, a 401, or roles changing on refetch, e.g. after accreditation revocation), every
 * cached server response is dropped so nothing from the previous identity can show.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, type ReactNode } from "react";

import { refreshCsrf, setUnauthorizedHandler } from "@/api/client";
import { authApi } from "@/api/endpoints";
import { ApiError, isTransient } from "@/api/errors";
import { resetRecovery, retryDelay, shouldRetry } from "@/api/recovery";
import { installResume } from "@/api/resume";
import type { Me } from "@/api/types";
import { StartupScreen } from "@/components/ui/Startup";

export const ME_KEY = ["auth", "me"] as const;

export interface AuthState {
  me: Me | null;
  loading: boolean;
  isParticipant: boolean;
  isCreator: boolean;
  isAdmin: boolean;
  /** Stable key for identity-dependent query keys: the account id or "anon". */
  viewerKey: string;
  login: (email: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
  setMe: (me: Me | null) => void;
  refresh: () => Promise<unknown>;
}

const AuthContext = createContext<AuthState | null>(null);

async function fetchMe(): Promise<Me | null> {
  try {
    return await authApi.me();
  } catch (error) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) return null;
    throw error;
  }
}

/** Identity plus privileges: a change means protected caches must go. */
export function privilegeSignature(me: Me | null | undefined): string {
  if (!me) return "anon";
  const orgs = me.creator_organizations.map((o) => o.id).sort();
  const m = me.membership;
  return JSON.stringify([
    me.id,
    [...me.roles].sort(),
    orgs,
    m?.status,
    m?.member_type,
    m?.college_code,
    m?.year_level,
  ]);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ME_KEY,
    queryFn: fetchMe,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    // A sleeping backend is waited for (bounded, D-048); a transient failure is never read
    // as "signed out", and a failed background refetch keeps the session already known.
    retry: shouldRetry,
    retryDelay,
  });
  const me = query.data ?? null;

  // One shared readiness probe resumes reads that gave up during a long cold start (D-053).
  useEffect(() => installResume(queryClient), [queryClient]);

  const dropProtected = useCallback(() => {
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
  }, [queryClient]);

  // Any 401 from the API: the session is gone.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (queryClient.getQueryData(ME_KEY)) {
        dropProtected();
        queryClient.setQueryData(ME_KEY, null);
      }
    });
    return () => setUnauthorizedHandler(null);
  }, [queryClient, dropProtected]);

  // Identity or privileges changed between two loads of /auth/me.
  const signature = privilegeSignature(me);
  const previous = useRef<string | null>(null);
  useEffect(() => {
    if (query.isPending) return;
    if (previous.current !== null && previous.current !== signature) dropProtected();
    previous.current = signature;
  }, [signature, query.isPending, dropProtected]);

  const login = useCallback(
    async (email: string, password: string) => {
      const profile = await authApi.login(email, password);
      await refreshCsrf().catch(() => undefined); // login rotates the CSRF token
      // Set the session first, then drop everything else: clear() would orphan the session
      // query's observers, leaving the previous identity on screen.
      previous.current = privilegeSignature(profile);
      queryClient.setQueryData(ME_KEY, profile);
      dropProtected();
      return profile;
    },
    [queryClient, dropProtected],
  );

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch {
      // The session may already be gone; clearing local state is what matters.
    }
    previous.current = "anon";
    queryClient.setQueryData(ME_KEY, null);
    dropProtected();
    await refreshCsrf().catch(() => undefined);
  }, [queryClient, dropProtected]);

  const setMe = useCallback(
    (value: Me | null) => {
      if (privilegeSignature(value) !== privilegeSignature(queryClient.getQueryData<Me | null>(ME_KEY))) {
        previous.current = privilegeSignature(value);
        queryClient.setQueryData(ME_KEY, value);
        dropProtected();
        return;
      }
      queryClient.setQueryData(ME_KEY, value);
    },
    [queryClient, dropProtected],
  );

  const value = useMemo<AuthState>(() => {
    const roles = me?.roles ?? [];
    return {
      me,
      loading: query.isPending,
      isParticipant: roles.includes("PARTICIPANT"),
      isCreator: roles.includes("SURVEY_CREATOR"),
      isAdmin: roles.includes("ADMINISTRATOR"),
      viewerKey: me?.id ?? "anon",
      login,
      logout,
      setMe,
      refresh: () => queryClient.invalidateQueries({ queryKey: ME_KEY }),
    };
  }, [me, query.isPending, login, logout, setMe, queryClient]);

  // Nothing renders until the session is known, so no page fetches under the wrong identity.
  // Until then a single /auth/me query is the start-up probe for every route.
  let gate: ReactNode = null;
  if (query.isPending) {
    gate = <StartupScreen waking={query.failureCount > 0 && isTransient(query.failureReason)} />;
  } else if (query.isError && query.data === undefined) {
    gate = query.isFetching ? (
      <StartupScreen waking />
    ) : (
      <StartupScreen
        failed
        error={query.error}
        onRetry={() => {
          resetRecovery();
          void query.refetch();
        }}
      />
    );
  }
  return <AuthContext.Provider value={value}>{gate ?? children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
