import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";

import { errorMessage } from "../api/client";

const defaultLoading = <p>Loading…</p>;
const defaultErrorRenderer = (err: unknown) => <p className="error">{errorMessage(err)}</p>;

type QueryStateFromResultProps<TData, TError = unknown> = {
  query: UseQueryResult<TData, TError>;
  children: (data: TData) => ReactNode;
  loading?: ReactNode;
  errorRenderer?: (error: TError) => ReactNode;
  empty?: ReactNode;
  /** Keep showing cached data when a background refetch fails instead of replacing it. */
  keepDataOnError?: boolean;
};

export function QueryStateFromResult<TData, TError = unknown>({
  query,
  children,
  loading = defaultLoading,
  errorRenderer = defaultErrorRenderer,
  empty = null,
  keepDataOnError = false,
}: QueryStateFromResultProps<TData, TError>) {
  if (query.isLoading) return <>{loading}</>;
  if (query.isError && (!keepDataOnError || query.data === undefined)) {
    return <>{errorRenderer(query.error)}</>;
  }
  if (query.data === undefined) return <>{empty}</>;
  return <>{children(query.data)}</>;
}

type QueryStateFromResultsProps = {
  queries: readonly UseQueryResult<unknown, unknown>[];
  children: ReactNode;
  loading?: ReactNode;
  errorRenderer?: (error: unknown) => ReactNode;
};

/** Gate a view that waits on several queries together (disabled queries do not block). */
export function QueryStateFromResults({
  queries,
  children,
  loading = defaultLoading,
  errorRenderer = defaultErrorRenderer,
}: QueryStateFromResultsProps) {
  if (queries.some((query) => query.isLoading)) return <>{loading}</>;
  const failed = queries.find((query) => query.isError);
  if (failed) return <>{errorRenderer(failed.error)}</>;
  return <>{children}</>;
}
