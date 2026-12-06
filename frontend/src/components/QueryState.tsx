import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";

type QueryStateFromResultProps<TData, TError = unknown> = {
  query: UseQueryResult<TData, TError>;
  children: (data: TData) => ReactNode;
  loading?: ReactNode;
  errorRenderer?: (error: TError) => ReactNode;
  empty?: ReactNode;
};

export function QueryStateFromResult<TData, TError = unknown>({
  query,
  children,
  loading = <p>Loading…</p>,
  errorRenderer = (err) => <p className="error">{String(err)}</p>,
  empty = null,
}: QueryStateFromResultProps<TData, TError>) {
  if (query.isLoading) return <>{loading}</>;
  if (query.isError) return <>{errorRenderer(query.error)}</>;
  if (query.data === undefined) return <>{empty}</>;
  return <>{children(query.data)}</>;
}
