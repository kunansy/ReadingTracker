import { keepPreviousData, skipToken, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { TrendKind } from "../api/schema";

const STALE_TIME_MS = 60_000;

export const systemKeys = {
  all: ["system-analytics"],
  summary: ["system-analytics", "summary"],
  overview: ["system-analytics", "overview"],
  chart: (name: string, params: object = {}) => ["system-analytics", name, params] as const,
} as const;

export function useOverview() {
  return useQuery({
    queryKey: systemKeys.overview,
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/overview")),
    staleTime: STALE_TIME_MS,
  });
}

export function useSystemSummary({ enabled }: { enabled: boolean }) {
  return useQuery({
    queryKey: systemKeys.summary,
    queryFn: () => unwrap(api.GET("/api/v1/system/summary")),
    staleTime: STALE_TIME_MS,
    enabled,
  });
}

export function useTrend(kind: TrendKind, lastDays: number) {
  return useQuery({
    queryKey: systemKeys.chart("trend", { kind, lastDays }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/system/analytics/trend", {
          params: { query: { kind, last_days: lastDays } },
        }),
      ),
    staleTime: STALE_TIME_MS,
    // The chart stays on screen while another period loads, with its legend and mode.
    placeholderData: keepPreviousData,
  });
}

export function useTotalRead(lastDays: number) {
  return useQuery({
    queryKey: systemKeys.chart("total-read", { lastDays }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/system/analytics/total-read", {
          params: { query: { last_days: lastDays } },
        }),
      ),
    staleTime: STALE_TIME_MS,
    // The chart stays on screen while another period loads, with its legend and mode.
    placeholderData: keepPreviousData,
  });
}

export function useReadingProgress(materialId: string, lastDays: number) {
  return useQuery({
    queryKey: systemKeys.chart("reading-progress", { materialId, lastDays }),
    queryFn: materialId
      ? () =>
          unwrap(
            api.GET("/api/v1/system/analytics/reading-progress", {
              params: { query: { material_id: materialId, last_days: lastDays } },
            }),
          )
      : skipToken,
    staleTime: STALE_TIME_MS,
  });
}

export function useActivityCalendar() {
  return useQuery({
    queryKey: systemKeys.chart("activity-calendar"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/activity-calendar")),
    staleTime: STALE_TIME_MS,
  });
}

export function useKnowledgeGrowth(lastDays: number) {
  return useQuery({
    queryKey: systemKeys.chart("knowledge-growth", { lastDays }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/system/analytics/knowledge-growth", {
          params: { query: { last_days: lastDays } },
        }),
      ),
    staleTime: STALE_TIME_MS,
    // The chart stays on screen while another period loads, with its legend and mode.
    placeholderData: keepPreviousData,
  });
}

export function useNoteDensity() {
  return useQuery({
    queryKey: systemKeys.chart("note-density"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/note-density")),
    staleTime: STALE_TIME_MS,
  });
}

export function useOutlineCandidates() {
  return useQuery({
    queryKey: systemKeys.chart("outline-candidates"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/outline-candidates")),
    staleTime: STALE_TIME_MS,
  });
}

export function useOutlineShare() {
  return useQuery({
    queryKey: systemKeys.chart("outline-share"),
    queryFn: () => unwrap(api.GET("/api/v1/system/analytics/outline-share")),
    staleTime: STALE_TIME_MS,
  });
}
