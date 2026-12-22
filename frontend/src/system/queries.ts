import { keepPreviousData, queryOptions, skipToken, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { TrendKind } from "../api/schema";

const STALE_TIME_MS = 60_000;

export const systemKeys = {
  all: ["system-analytics"],
  summary: ["system-analytics", "summary"],
  overview: ["system-analytics", "overview"],
  chart: (name: string, params: object = {}) => ["system-analytics", name, params] as const,
  readingProgress: (materialId: string, lastDays: number) =>
    ["system-analytics", "reading-progress", { materialId, lastDays }] as const,
} as const;

/** The `meta` key of a mutation that changes none of the numbers of the day. */
export const KEEPS_OVERVIEW = "keepsOverview";
export const keepsOverview = { [KEEPS_OVERVIEW]: true } as const;

export function overviewOptions() {
  return queryOptions({
    queryKey: systemKeys.overview,
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/overview")),
    staleTime: STALE_TIME_MS,
  });
}

export function useOverview() {
  return useQuery(overviewOptions());
}

export function useSystemSummary({ enabled }: { enabled: boolean }) {
  return useQuery({
    queryKey: systemKeys.summary,
    queryFn: () => unwrap(api.GET("/api/v1/system/summary")),
    staleTime: STALE_TIME_MS,
    enabled,
  });
}

/*
 * The options of a chart, shared by its hook and by the prefetch of the slide next to the one
 * on screen: the same key and stale time, or the prefetched answer would be asked for again.
 */
export function trendOptions(kind: TrendKind, lastDays: number) {
  return queryOptions({
    queryKey: systemKeys.chart("trend", { kind, lastDays }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/system/analytics/trend", {
          params: { query: { kind, last_days: lastDays } },
        }),
      ),
    staleTime: STALE_TIME_MS,
  });
}

export function totalReadOptions(lastDays: number) {
  return queryOptions({
    queryKey: systemKeys.chart("total-read", { lastDays }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/system/analytics/total-read", {
          params: { query: { last_days: lastDays } },
        }),
      ),
    staleTime: STALE_TIME_MS,
  });
}

export function activityCalendarOptions() {
  return queryOptions({
    queryKey: systemKeys.chart("activity-calendar"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/activity-calendar")),
    staleTime: STALE_TIME_MS,
  });
}

export function knowledgeGrowthOptions(lastDays: number) {
  return queryOptions({
    queryKey: systemKeys.chart("knowledge-growth", { lastDays }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/system/analytics/knowledge-growth", {
          params: { query: { last_days: lastDays } },
        }),
      ),
    staleTime: STALE_TIME_MS,
  });
}

export function noteDensityOptions() {
  return queryOptions({
    queryKey: systemKeys.chart("note-density"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/note-density")),
    staleTime: STALE_TIME_MS,
  });
}

export function outlineCandidatesOptions() {
  return queryOptions({
    queryKey: systemKeys.chart("outline-candidates"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/outline-candidates")),
    staleTime: STALE_TIME_MS,
  });
}

export function outlineShareOptions() {
  return queryOptions({
    queryKey: systemKeys.chart("outline-share"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/outline-share")),
    staleTime: STALE_TIME_MS,
  });
}

export function useTrend(kind: TrendKind, lastDays: number) {
  return useQuery({
    ...trendOptions(kind, lastDays),
    // The chart stays on screen while another period loads, with its legend and mode.
    placeholderData: keepPreviousData,
  });
}

export function useTotalRead(lastDays: number) {
  return useQuery({
    ...totalReadOptions(lastDays),
    // The chart stays on screen while another period loads, with its legend and mode.
    placeholderData: keepPreviousData,
  });
}

export function useReadingProgress(materialId: string, lastDays: number) {
  return useQuery({
    queryKey: systemKeys.readingProgress(materialId, lastDays),
    queryFn: materialId
      ? () =>
          unwrap(
            api.GET("/api/v1/system/analytics/reading-progress", {
              params: { query: { material_id: materialId, last_days: lastDays } },
            }),
          )
      : skipToken,
    staleTime: STALE_TIME_MS,
    // Another period of the same material keeps its chart; another material is not this one.
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[2].materialId === materialId ? previous : undefined,
  });
}

export function useActivityCalendar() {
  return useQuery(activityCalendarOptions());
}

export function useKnowledgeGrowth(lastDays: number) {
  return useQuery({
    ...knowledgeGrowthOptions(lastDays),
    // The chart stays on screen while another period loads, with its legend and mode.
    placeholderData: keepPreviousData,
  });
}

export function useNoteDensity() {
  return useQuery(noteDensityOptions());
}

export function useOutlineCandidates() {
  return useQuery(outlineCandidatesOptions());
}

export function useOutlineShare() {
  return useQuery(outlineShareOptions());
}
