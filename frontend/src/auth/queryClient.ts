import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { authKeys, isUnauthorized } from "./queries";

const MAX_RETRIES = 3;
const STALE_TIME_MS = 30_000;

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
        retry: (failureCount, error) => !isUnauthorized(error) && failureCount < MAX_RETRIES,
      },
    },
  });
  return queryClient;
}
