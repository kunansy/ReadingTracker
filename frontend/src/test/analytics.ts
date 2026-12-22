import type {
  GetOverviewResponse,
  GetTrendResponse,
  SpanStatsResponse,
  TrendDay,
} from "../api/schema";
import { addDays } from "../charts/format";

export const TODAY = "2026-12-19";
export const ANALYTICS = "/api/v1/system/analytics";

export const OVERVIEW: GetOverviewResponse = {
  today: TODAY,
  pages_today: 42,
  notes_today: 0,
  reading_streak: { current: 5, longest: 61 },
  notes_streak: { current: 0, longest: 9 },
  pages_this_month: 610,
  projected_pages: 320,
  notes_this_month: 3,
  best_notes_month: { month: "2026-03-01", amount: 31 },
  outline_ready: 4,
  total_pages: 68_887,
  total_notes: 1512,
  active_days: 1157,
  pages_goal: 40,
  notes_goal: 1,
  repeat_streak: { current: 0, longest: 4 },
  repeats_today: 0,
  repeat_due: 3,
  pages_last_7_days: 260,
  pages_previous_7_days: 200,
  notes_last_7_days: 1,
  notes_previous_7_days: 2,
  best_pages_month: { month: "2024-10-01", amount: 2140 },
  closest_material: {
    material_id: "018e0000-0000-7000-8000-000000000001",
    title: "Designing Data-Intensive Applications",
    remaining_pages: 12,
  },
};

/** The last `count` days, ending today. */
export function span(count: number): string[] {
  return Array.from({ length: count }, (_, index) => addDays(TODAY, index - count + 1));
}

/** A trend of `count` days with `amount` on every second day. */
export function trend(count: number, amount = 10): GetTrendResponse {
  const days: TrendDay[] = span(count).map((date, index) => ({
    date,
    amount: index % 2 ? amount : 0,
    has_completion: false,
  }));
  const active = days.filter((day) => day.amount > 0);
  const total = active.length * amount;
  const summary: SpanStatsResponse = {
    total,
    active_days: active.length,
    mean: count ? total / count : 0,
    median: 0,
    typical_day: active.length ? amount : 0,
    best_day: active[0] ? { date: active[0].date, amount } : null,
  };
  return { days, summary };
}
