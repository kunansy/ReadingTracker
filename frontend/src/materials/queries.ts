import {
  keepPreviousData,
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
import type { MaterialFilters } from "./search";
import { sortTitles, type MaterialTitles } from "./titles";

const LOOKUP_STALE_TIME_MS = 5 * 60 * 1000;

type CompletedFilters = MaterialFilters & { is_outlined?: boolean };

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

export function useMaterialTags() {
  return useQuery({
    queryKey: materialKeys.tags,
    queryFn: () => unwrap(api.GET("/api/v1/materials/tags")),
    staleTime: LOOKUP_STALE_TIME_MS,
  });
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

export function useMaterialTitles() {
  return useQuery({
    queryKey: materialKeys.titles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/titles")),
    select: toSortedTitles,
  });
}

export function useReadMaterialTitles() {
  return useQuery({
    queryKey: materialKeys.readTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/read-titles")),
    select: toSortedTitles,
    staleTime: LOOKUP_STALE_TIME_MS,
  });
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

export function useMaterial(materialId: string | null | undefined) {
  return useQuery({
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

/** How far the materials being read are, by material id. */
export function useReadingProgress() {
  return useQuery({
    queryKey: materialKeys.readingProgress,
    queryFn: () => unwrap(api.GET("/api/v1/materials/reading/progress")),
    select: byMaterialId,
  });
}

function byMaterialId(
  response: ListReadingProgressResponse,
): ReadonlyMap<string, ReadingProgressItem> {
  return new Map(response.items.map((item) => [item.material_id, item]));
}

/** The statistics of a material being read or completed; nothing is requested without an id. */
export function useMaterialAnalytics(materialId: string | null) {
  return useQuery({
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

/** A page of the completed materials that are being read once more. */
export function useRereadingMaterials(nextToken: string | undefined, order: Order) {
  return useQuery({
    queryKey: materialKeys.rereadingList(nextToken, order),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/rereading", {
          params: { query: { next_token: nextToken, page_size: PAGE_SIZE, order } },
        }),
      ),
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
