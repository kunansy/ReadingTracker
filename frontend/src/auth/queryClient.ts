import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { ApiError, isNotImplemented } from "../api/client";
import { systemKeys } from "../system/queries";
import { authKeys, isUnauthorized } from "./queries";

/** The `meta` key of a mutation that changes none of the numbers of the day. */
export const KEEPS_OVERVIEW = "keepsOverview";
export const keepsOverview = { [KEEPS_OVERVIEW]: true } as const;

const MAX_RETRIES = 3;
const STALE_TIME_MS = 30_000;
const SERVER_ERROR = 500;

/** A refused request (4xx, 501) gets the same answer again; only a failed one is worth repeating. */
function isTransient(error: unknown): boolean {
  if (!(error instanceof ApiError)) {
    return true;
  }
  return error.status >= SERVER_ERROR && !isNotImplemented(error);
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
    mutationCache: new MutationCache({
      onError: endSessionOnUnauthorized,
      // Any change may move the numbers of the day, which every page shows.
      onSuccess: (_data, _variables, _context, mutation) => {
        if (mutation.meta?.[KEEPS_OVERVIEW] !== true) {
          void queryClient.invalidateQueries({ queryKey: systemKeys.overview });
        }
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: STALE_TIME_MS,
        retry: (failureCount, error) => isTransient(error) && failureCount < MAX_RETRIES,
      },
    },
  });
  return queryClient;
}
