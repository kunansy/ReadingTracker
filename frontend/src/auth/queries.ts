import {
  type QueryClient,
  queryOptions,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api, ApiError, unwrap, unwrapEmpty } from "../api/client";
import type { LoginRequest, SessionResponse } from "../api/schema";
import { LINK_REF_CACHE_PREFIX, NOTE_DRAFT_KEY } from "../notes/storage";
import { keepsOverview } from "../system/queries";

const UNAUTHORIZED = 401;

export const authKeys = {
  session: ["auth", "session"],
} as const;

export function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === UNAUTHORIZED;
}

/** Resolves to null when nobody is logged in, so only a real failure is an error. */
export async function fetchSession(): Promise<SessionResponse | null> {
  try {
    return await unwrap(api.GET("/api/v1/auth/me"));
  } catch (error) {
    if (isUnauthorized(error)) {
      return null;
    }
    throw error;
  }
}

export function sessionOptions() {
  return queryOptions({
    queryKey: authKeys.session,
    queryFn: fetchSession,
    retry: false,
    staleTime: Infinity,
  });
}

export function useSession() {
  return useQuery(sessionOptions());
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (credentials: LoginRequest) =>
      unwrap(api.POST("/api/v1/auth/login", { body: credentials })),
    onSuccess: (session) => {
      resetUserState(queryClient);
      queryClient.setQueryData(authKeys.session, session);
    },
  });
}

/** Removes what the notes pages keep in localStorage. */
export function clearLocalNotes(storage: Storage): void {
  const keys = Array.from({ length: storage.length }, (_, index) => storage.key(index));
  for (const key of keys) {
    if (key !== null && (key.startsWith(LINK_REF_CACHE_PREFIX) || key === NOTE_DRAFT_KEY)) {
      storage.removeItem(key);
    }
  }
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    // The strip is still on the page: its refetch would go without a session.
    meta: keepsOverview,
    mutationFn: () => unwrapEmpty(api.POST("/api/v1/auth/logout")),
    onSuccess: () => {
      queryClient.setQueryData(authKeys.session, null);
      resetUserState(queryClient);
    },
  });
}

/**
 * Forgets the data of the previous user: the next one may log in on the same tab.
 * A 401 does not call it: removing the queries of the mounted pages refetches them.
 */
export function resetUserState(queryClient: QueryClient): void {
  clearLocalNotes(localStorage);
  // clear() would also drop the session query from under the route guard watching it
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== authKeys.session[0] });
  queryClient.getMutationCache().clear();
}
