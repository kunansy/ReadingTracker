import { useState } from "react";
import type { UseQueryResult } from "@tanstack/react-query";

type LoadState = Pick<UseQueryResult, "data" | "isFetching" | "isFetchedAfterMount">;

/**
 * Whether the query has held data that was not being refetched. It stays true through later
 * refetches, so a form that starts from the data is mounted once and keeps what is typed.
 */
export function useLoadedOnce(query: LoadState): boolean {
  const [wasSettledOnMount] = useState(() => !query.isFetching);

  return query.data !== undefined && (wasSettledOnMount || query.isFetchedAfterMount);
}
