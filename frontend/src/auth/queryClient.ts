import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { ApiError } from "../api/client";
import { authKeys, isUnauthorized } from "./queries";

const MAX_RETRIES = 3;
const STALE_TIME_MS = 30_000;
const SERVER_ERROR = 500;

/** A refused request (4xx) gets the same answer again; only a failed one is worth repeating. */
function isTransient(error: unknown): boolean {
  return !(error instanceof ApiError) || error.status >= SERVER_ERROR;
}

/** A client that drops the session on any 401, which sends the user to the login page. */
export function createQueryClient(): QueryClient {
  const endSessionOnUnauthorized = (error: unknown) => {
    if (isUnauthorized(error)) {
      queryClient.setQueryData(authKeys.session, null);
    }
  };

  const queryClient: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: endSessionOnUnauthorized }),
    mutationCache: new MutationCache({ onError: endSessionOnUnauthorized }),
    defaultOptions: {
      queries: {
        staleTime: STALE_TIME_MS,
        retry: (failureCount, error) => isTransient(error) && failureCount < MAX_RETRIES,
      },
    },
  });
  return queryClient;
}
