import { queryOptions } from "@tanstack/react-query";

import { api, PAGE_SIZE, unwrap } from "../api/client";
import type { Order } from "../api/schema";

export const readingLogKeys = {
  all: ["reading_logs"],
  list: (query: object) => ["reading_logs", "list", query] as const,
} as const;

export interface ReadingLogFilters {
  materialId: string;
  fromDate: string;
  toDate: string;
}

export function readReadingLogFilters(params: URLSearchParams): ReadingLogFilters {
  return {
    materialId: params.get("material_id") ?? "",
    fromDate: params.get("from_date") ?? "",
    toDate: params.get("to_date") ?? "",
  };
}

export function readingLogListOptions(
  { materialId, fromDate, toDate }: ReadingLogFilters,
  nextToken: string | undefined,
  order: Order,
) {
  return queryOptions({
    queryKey: readingLogKeys.list({ materialId, fromDate, toDate, nextToken, order }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/reading_logs/", {
          params: {
            query: {
              material_id: materialId || undefined,
              from_date: fromDate || undefined,
              to_date: toDate || undefined,
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order,
            },
          },
        }),
      ),
  });
}
