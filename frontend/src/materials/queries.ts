import { skipToken, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { ListReadingProgressResponse, ReadingProgressItem } from "../api/schema";
import type { MaterialFilters } from "./search";

const LOOKUP_STALE_TIME_MS = 5 * 60 * 1000;

type CompletedFilters = MaterialFilters & { is_outlined?: boolean };

/** A stable stand-in for titles that are not loaded yet, so that memos depending on them hold. */
export const NO_TITLES: Readonly<Record<string, string>> = {};

export const materialKeys = {
  all: ["materials"],
  tags: ["materials", "tags"],
  authors: ["materials", "authors"],
  titles: ["materials", "titles"],
  readTitles: ["materials", "read_titles"],
  readingNow: ["materials", "reading_now"],
  readingTitles: ["materials", "reading_titles"],
  withCardsTitles: ["materials", "with_cards_titles"],
  queue: ["materials", "queue"],
  queueList: (filters: MaterialFilters, nextToken: string | undefined, order: string) =>
    ["materials", "queue", filters, nextToken, order] as const,
  reading: ["materials", "reading"],
  readingList: (nextToken: string | undefined, order: string) =>
    ["materials", "reading", "list", nextToken, order] as const,
  readingProgress: ["materials", "reading", "progress"],
  readingAnalytics: (materialId: string) =>
    ["materials", "reading", "analytics", materialId] as const,
  byId: (materialId: string) => ["materials", materialId] as const,
  completionInfo: (materialId: string) => ["materials", materialId, "completion-info"] as const,
  repeat: (query: object) => ["materials", "repeat", query] as const,
  completedItem: (materialId: string) => ["materials", "completed", "item", materialId] as const,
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

export function useMaterialTitles() {
  return useQuery({
    queryKey: materialKeys.titles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/titles")),
  });
}

export function useReadMaterialTitles() {
  return useQuery({
    queryKey: materialKeys.readTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/read-titles")),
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
    staleTime: LOOKUP_STALE_TIME_MS,
  });
}

export function useMaterialsWithCardsTitles() {
  return useQuery({
    queryKey: materialKeys.withCardsTitles,
    queryFn: () => unwrap(api.GET("/api/v1/materials/with-cards-titles")),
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

/** The statistics of a material being read; nothing is requested without an id. */
export function useReadingAnalytics(materialId: string | null) {
  return useQuery({
    queryKey: materialKeys.readingAnalytics(materialId ?? ""),
    queryFn: materialId
      ? () =>
          unwrap(
            api.GET("/api/v1/materials/reading/{material_id}/analytics", {
              params: { path: { material_id: materialId } },
            }),
          )
      : skipToken,
  });
}
