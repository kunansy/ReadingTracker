import {
  keepPreviousData,
  queryOptions,
  skipToken,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api, PAGE_SIZE, unwrap } from "../api/client";
import type {
  ListMaterialTitlesResponse,
  ListReadingProgressResponse,
  Order,
  ReadingProgressItem,
} from "../api/schema";
import type { CompletedFilters, MaterialFilters } from "./search";
import { sortTitles, type MaterialTitles } from "./titles";

const LOOKUP_STALE_TIME_MS = 5 * 60 * 1000;

export const materialKeys = {
  all: ["materials"],
  tags: ["materials", "tags"],
  authors: ["materials", "authors"],
  titles: ["materials", "titles"],
  readTitles: ["materials", "read_titles"],
  readingNow: ["materials", "reading_now"],
  readingTitles: ["materials", "reading_titles"],
  rereadingTitles: ["materials", "rereading_titles"],
  withCardsTitles: ["materials", "with_cards_titles"],
  queueList: (filters: MaterialFilters, nextToken: string | undefined, order: string) =>
    ["materials", "queue", filters, nextToken, order] as const,
  readingList: (nextToken: string | undefined, order: string) =>
    ["materials", "reading", "list", nextToken, order] as const,
  readingProgress: ["materials", "reading", "progress"],
  rereadingList: (nextToken: string | undefined, order: string) =>
    ["materials", "rereading", "list", nextToken, order] as const,
  analyticsAll: ["materials", "analytics"],
  analytics: (materialId: string) => ["materials", "analytics", materialId] as const,
  byId: (materialId: string) => ["materials", materialId] as const,
  completionInfo: (materialId: string) => ["materials", materialId, "completion-info"] as const,
  repeat: (query: object) => ["materials", "repeat", query] as const,
  completedList: (filters: CompletedFilters, nextToken: string | undefined, order: string) =>
    ["materials", "completed", "list", filters, nextToken, order] as const,
} as const;

/*
 * The options of a request are shared by the page and by the loader of its route: the same key
 * and stale time, or the page would ask again for what the loader has asked for.
 */
export function materialTagsOptions() {
  return queryOptions({
    queryKey: materialKeys.tags,
    queryFn: () => unwrap(api.GET("/api/v1/materials/tags")),
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

export function useMaterialTags() {
  return useQuery(materialTagsOptions());
}

export function useMaterialAuthors() {
  return useQuery({
    queryKey: materialKeys.authors,
    queryFn: () => unwrap(api.GET("/api/v1/materials/authors")),
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

function toSortedTitles(response: ListMaterialTitlesResponse): MaterialTitles {
  return sortTitles(response.items);
}

export function materialTitlesOptions() {
  return queryOptions({
    queryKey: materialKeys.titles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/titles")),
    select: toSortedTitles,
  });
}

export function useMaterialTitles() {
  return useQuery(materialTitlesOptions());
}

export function readMaterialTitlesOptions() {
  return queryOptions({
    queryKey: materialKeys.readTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/read-titles")),
    select: toSortedTitles,
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

export function useReadMaterialTitles() {
  return useQuery(readMaterialTitlesOptions());
}

export function useMaterialReadingNow() {
  return useQuery({
    queryKey: materialKeys.readingNow,
    queryFn: () => unwrap(api.GET("/api/v1/reading_logs/material-reading-now")),
  });
}

export function useReadingMaterialTitles() {
  return useQuery({
    queryKey: materialKeys.readingTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/reading-titles")),
    select: toSortedTitles,
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

/** The titles of the completed materials that are being read once more. */
export function useRereadingMaterialTitles() {
  return useQuery({
    queryKey: materialKeys.rereadingTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/rereading-titles")),
    select: toSortedTitles,
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

export function useMaterialsWithCardsTitles() {
  return useQuery({
    queryKey: materialKeys.withCardsTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/with-cards-titles")),
    select: toSortedTitles,
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

export function materialOptions(materialId: string | null | undefined) {
  return queryOptions({
    queryKey: materialKeys.byId(materialId ?? ""),
    queryFn: materialId
      ? () =>
          unwrap(
            api.GET("/api/v1/materials/{material_id}", {
              params: { path: { material_id: materialId } },
            }),
          )
      : skipToken,
  });
}

export function useMaterial(materialId: string | null | undefined) {
  return useQuery(materialOptions(materialId));
}

export function readingProgressOptions() {
  return queryOptions({
    queryKey: materialKeys.readingProgress,
    queryFn: () => unwrap(api.GET("/api/v1/materials/reading/progress")),
    select: byMaterialId,
  });
}

/** How far the materials being read are, by material id. */
export function useReadingProgress() {
  return useQuery(readingProgressOptions());
}

function byMaterialId(
  response: ListReadingProgressResponse,
): ReadonlyMap<string, ReadingProgressItem> {
  return new Map(response.items.map((item) => [item.material_id, item]));
}

export function materialAnalyticsOptions(materialId: string | null) {
  return queryOptions({
    queryKey: materialKeys.analytics(materialId ?? ""),
    queryFn: materialId
      ? () =>
          unwrap(
            api.GET("/api/v1/materials/{material_id}/analytics", {
              params: { path: { material_id: materialId } },
            }),
          )
      : skipToken,
  });
}

/** The statistics of a material being read or completed; nothing is requested without an id. */
export function useMaterialAnalytics(materialId: string | null) {
  return useQuery(materialAnalyticsOptions(materialId));
}

export function queueListOptions(
  filters: MaterialFilters,
  nextToken: string | undefined,
  order: Order,
) {
  return queryOptions({
    queryKey: materialKeys.queueList(filters, nextToken, order),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/queue", {
          params: {
            query: { ...filters, next_token: nextToken ?? null, page_size: PAGE_SIZE, order },
          },
        }),
      ),
  });
}

export function readingListOptions(nextToken: string | undefined, order: Order) {
  return queryOptions({
    queryKey: materialKeys.readingList(nextToken, order),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/reading", {
          params: { query: { next_token: nextToken ?? null, page_size: PAGE_SIZE, order } },
        }),
      ),
  });
}

export function completedListOptions(
  filters: CompletedFilters,
  nextToken: string | undefined,
  order: Order,
) {
  return queryOptions({
    queryKey: materialKeys.completedList(filters, nextToken, order),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/completed", {
          params: {
            query: { ...filters, next_token: nextToken ?? null, page_size: PAGE_SIZE, order },
          },
        }),
      ),
  });
}

export function repeatListOptions(
  isOnlyOutlined: boolean,
  nextToken: string | undefined,
  order: Order,
) {
  const query = {
    ...(isOnlyOutlined ? { only_outlined: true } : {}),
    next_token: nextToken ?? null,
    page_size: PAGE_SIZE,
    order,
  };
  return queryOptions({
    queryKey: materialKeys.repeat(query),
    queryFn: () => unwrap(api.GET("/api/v1/materials/repeat", { params: { query } })),
  });
}

/** A page of the completed materials that are being read once more. */
export function rereadingListOptions(nextToken: string | undefined, order: Order) {
  return queryOptions({
    queryKey: materialKeys.rereadingList(nextToken, order),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/rereading", {
          params: { query: { next_token: nextToken ?? null, page_size: PAGE_SIZE, order } },
        }),
      ),
  });
}

export function useRereadingMaterials(nextToken: string | undefined, order: Order) {
  return useQuery({
    ...rereadingListOptions(nextToken, order),
    placeholderData: keepPreviousData,
  });
}

interface StartRereadVariables {
  materialId: string;
  startedAt: string;
}

/** Starts reading a completed material once more. */
export function useStartReread() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ materialId, startedAt }: StartRereadVariables) =>
      unwrap(
        api.POST("/api/v1/materials/{material_id}/rereads", {
          params: { path: { material_id: materialId } },
          body: { started_at: startedAt },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: materialKeys.all });
    },
  });
}

interface CompleteRereadVariables {
  materialId: string;
  completedAt: string;
}

/**
 * Ends the open reread of a material. The server removes a reread that has no records
 * (`is_deleted`) and refuses one that is not read to the end.
 */
export function useCompleteReread() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ materialId, completedAt }: CompleteRereadVariables) =>
      unwrap(
        api.POST("/api/v1/materials/{material_id}/rereads/complete", {
          params: { path: { material_id: materialId } },
          body: { completed_at: completedAt },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: materialKeys.all });
    },
  });
}
