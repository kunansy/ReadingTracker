import type { GetOverviewResponse } from "../../src/api/schema";
import { mockUuid } from "./mockApi";

const TODAY = "2026-12-19";
const DAY_MS = 86_400_000;
const CALENDAR_DAYS = 371;
const TYPES = ["book", "lecture", "article", "audiobook", "course"] as const;
const TITLES = [
  "Designing Data-Intensive Applications: The Big Ideas Behind Reliable, Scalable, and Maintainable Systems",
  "Чистая архитектура",
  "SICP",
  "The Pragmatic Programmer",
];

function day(offset: number): string {
  return new Date(Date.parse(`${TODAY}T00:00:00Z`) + offset * DAY_MS).toISOString().slice(0, 10);
}

/** A repeatable stand-in for randomness: the same index always gives the same amount. */
function amount(index: number, max: number): number {
  const wave = Math.abs(Math.sin(index * 12.9898) * 43_758.5453) % 1;
  return wave < 0.3 ? 0 : Math.round(wave * max);
}

function lastDays(query: URLSearchParams): number {
  return Number(query.get("last_days") ?? "30");
}

function span(size: number): string[] {
  return Array.from({ length: size }, (_, index) => day(index - size + 1));
}

function running(size: number, start: number, max: number): number[] {
  let total = start;
  return Array.from({ length: size }, (_, index) => (total += amount(index + start, max)));
}

function trend(query: URLSearchParams): unknown {
  const kind = query.get("kind") ?? "reading";
  const max = kind === "reading" ? 90 : 4;
  const days = span(lastDays(query)).map((date, index) => ({
    date,
    amount: amount(index + kind.length, max),
    has_completion: kind === "reading" && index % 9 === 4,
  }));
  const active = days.filter((item) => item.amount > 0);
  const total = days.reduce((sum, item) => sum + item.amount, 0);
  const sorted = active.map((item) => item.amount).sort((a, b) => a - b);
  const best = active.reduce<(typeof days)[number] | null>(
    (top, item) => (item.amount > (top?.amount ?? 0) ? item : top),
    null,
  );
  return {
    days,
    summary: {
      total,
      active_days: active.length,
      mean: Math.round((total / days.length) * 100) / 100,
      median: sorted[Math.floor(sorted.length / 2)] ?? 0,
      typical_day: sorted[Math.floor(sorted.length / 2)] ?? 0,
      best_day: best ? { date: best.date, amount: best.amount } : null,
    },
  };
}

function totalRead(query: URLSearchParams): unknown {
  const size = lastDays(query);
  const starts = [20_138, 45_696, 1_865, 1_084, 104];
  const steps = [40, 120, 12, 30, 2];
  return {
    dates: span(size),
    series: Object.fromEntries(
      TYPES.map((type, index) => [type, running(size, starts[index] ?? 0, steps[index] ?? 1)]),
    ),
  };
}

function readingProgress(query: URLSearchParams): unknown {
  const size = Math.min(lastDays(query), 18);
  const totals = running(size, 120, 35);
  return {
    pages: 640,
    days: span(size).map((date, index) => ({ date, total: totals[index] ?? 0 })),
  };
}

function activityCalendar(): unknown {
  const days = Array.from({ length: CALENDAR_DAYS }, (_, index) => ({
    date: day(index - CALENDAR_DAYS + 1),
    pages: amount(index, 110),
    notes: index % 23 === 0 ? 1 + (index % 4) : 0,
  })).filter((item) => item.pages > 0 || item.notes > 0);
  return { start: day(1 - CALENDAR_DAYS), stop: TODAY, days };
}

function knowledgeGrowth(query: URLSearchParams): unknown {
  const size = lastDays(query);
  return {
    dates: span(size),
    notes: running(size, 1_420, 3),
    links: running(size, 610, 2),
    cards: running(size, 96, 1),
  };
}

function noteDensity(): unknown {
  const months = Array.from({ length: 12 }, (_, index) => {
    const month = new Date(Date.UTC(2026, index, 1)).toISOString().slice(0, 10);
    const notes = amount(index + 3, 24);
    const pages = 400 + amount(index, 900);
    return { month, notes, pages, notes_per_100_pages: Math.round((notes / pages) * 10_000) / 100 };
  });
  const byType = [
    { material_type: "book", notes: 61, pages: 3_240 },
    { material_type: "lecture", notes: 9, pages: 5_120 },
    { material_type: "article", notes: 6, pages: 410 },
  ].map((item) => ({
    ...item,
    notes_per_100_pages: Math.round((item.notes / item.pages) * 10_000) / 100,
  }));
  return { months, by_type: byType };
}

function outlineCandidates(): unknown {
  return {
    items: TITLES.map((title, index) => ({
      material_id: mockUuid("material", index),
      title,
      material_type: TYPES[index % TYPES.length],
      notes_count: Math.max(0, 7 - index * 3),
      completed_at: `${day(-index * 12)}T10:00:00Z`,
    })),
  };
}

const OUTLINE_SHARE = {
  items: [
    { material_type: "article", outlined: 9, total: 88 },
    { material_type: "audiobook", outlined: 0, total: 3 },
    { material_type: "book", outlined: 47, total: 111 },
    { material_type: "course", outlined: 1, total: 2 },
    { material_type: "lecture", outlined: 21, total: 826 },
  ],
};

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
  total_notes: 1_512,
  active_days: 1_157,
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

const SUMMARY = {
  tracker_statistics: {
    started_at: "2020-12-12",
    finished_at: TODAY,
    duration: 2199,
    duration_period: "6 years, 9 days",
    active_days: 1157,
    mean: 46.67,
    median: 30,
    pages_read: { audiobook: 1084, book: 20_138, article: 1865, course: 104, lecture: 45_696 },
    materials_completed: { audiobook: 3, book: 111, course: 2, article: 88, lecture: 826 },
    total_materials_completed: 1030,
    total_pages_read: 68_887,
    max_log_record: {
      log_id: mockUuid("log", 0),
      material_id: mockUuid("material", 0),
      material_title: TITLES[2],
      count: 266,
      date: "2026-05-10",
    },
  },
};

/** Nothing is unseen: an announcement over every page would hide what the specs look at. */
export const ACHIEVEMENTS = {
  ladders: [
    {
      kind: "pages_total",
      value: 69_182,
      level: 72,
      last_threshold: 69_000,
      last_earned_at: "2026-12-04",
      next_threshold: 70_000,
    },
    {
      kind: "notes_total",
      value: 3359,
      level: 337,
      last_threshold: 3350,
      last_earned_at: "2026-11-02",
      next_threshold: 3360,
    },
    {
      kind: "reading_streak",
      value: 12,
      level: 5,
      last_threshold: 10,
      last_earned_at: "2026-12-17",
      next_threshold: 14,
    },
    {
      kind: "repeats_total",
      value: 0,
      level: 0,
      last_threshold: null,
      last_earned_at: null,
      next_threshold: 1,
    },
  ],
  periods: [
    {
      kind: "week_pages",
      period: "2026-12-14",
      value: 290,
      thresholds: [
        { threshold: 250, earned_at: "2026-12-18" },
        { threshold: 350, earned_at: null },
        { threshold: 500, earned_at: null },
        { threshold: 750, earned_at: null },
      ],
    },
    {
      kind: "month_notes",
      period: "2026-12-01",
      value: 6,
      thresholds: [
        { threshold: 5, earned_at: "2026-12-11" },
        { threshold: 10, earned_at: null },
        { threshold: 20, earned_at: null },
        { threshold: 40, earned_at: null },
      ],
    },
  ],
  unseen: [],
};

const SYSTEM = "/api/v1/system";
const HANDLERS: Readonly<Record<string, (query: URLSearchParams) => unknown>> = {
  [`${SYSTEM}/summary`]: () => SUMMARY,
  [`${SYSTEM}/achievements`]: () => ACHIEVEMENTS,
  [`${SYSTEM}/analytics/overview`]: () => OVERVIEW,
  [`${SYSTEM}/analytics/trend`]: trend,
  [`${SYSTEM}/analytics/total-read`]: totalRead,
  [`${SYSTEM}/analytics/reading-progress`]: readingProgress,
  [`${SYSTEM}/analytics/activity-calendar`]: activityCalendar,
  [`${SYSTEM}/analytics/knowledge-growth`]: knowledgeGrowth,
  [`${SYSTEM}/analytics/note-density`]: noteDensity,
  [`${SYSTEM}/analytics/outline-candidates`]: outlineCandidates,
  [`${SYSTEM}/analytics/outline-share`]: () => OUTLINE_SHARE,
};

/**
 * Hand-made analytics replies: values generated from the schema alone repeat one date
 * and one number, which draws no chart.
 */
export function mockAnalytics(url: URL): unknown {
  return HANDLERS[url.pathname]?.(url.searchParams);
}
