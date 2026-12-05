import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError, unwrap, unwrapEmpty } from "../api/client";
import type { LoginRequest, SessionResponse } from "../api/schema";

const UNAUTHORIZED = 401;
const LOCAL_NOTE_CACHE_PREFIX = "link-ref-";
const LOCAL_NOTE_DRAFT_KEY = "add-note-draft";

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

export function useSession() {
  return useQuery({
    queryKey: authKeys.session,
    queryFn: fetchSession,
    retry: false,
    staleTime: Infinity,
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (credentials: LoginRequest) =>
      unwrap(api.POST("/api/v1/auth/login", { body: credentials })),
    onSuccess: (session) => {
      queryClient.setQueryData(authKeys.session, session);
    },
  });
}

/** Removes what the pages keep in localStorage: both entries hold note text. */
export function clearLocalNotes(storage: Storage): void {
  const keys = Array.from({ length: storage.length }, (_, index) => storage.key(index));
  for (const key of keys) {
    if (key !== null && (key.startsWith(LOCAL_NOTE_CACHE_PREFIX) || key === LOCAL_NOTE_DRAFT_KEY)) {
      storage.removeItem(key);
    }
  }
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrapEmpty(api.POST("/api/v1/auth/logout")),
    onSuccess: () => {
      clearLocalNotes(localStorage);
      queryClient.setQueryData(authKeys.session, null);
      // clear() would also drop the session query from under the route guard watching it
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== authKeys.session[0] });
      queryClient.getMutationCache().clear();
    },
  });
}
