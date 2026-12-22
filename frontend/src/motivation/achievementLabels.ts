import type { AchievementKind } from "../api/schema";
import { formatNumber, plural } from "../charts/format";

const FULL_WEEK_DAYS = 7;

export const KIND_TITLES: Readonly<Record<AchievementKind, string>> = {
  pages_total: "Pages read",
  materials_completed: "Materials completed",
  notes_total: "Notes written",
  repeats_total: "Repeats",
  outlines_total: "Outlines",
  reading_streak: "Reading streak",
  notes_streak: "Notes streak",
  repeat_streak: "Repeat streak",
  best_day_pages: "Best day of reading",
  best_day_notes: "Best day of notes",
  week_reading_days: "Days of reading",
  week_pages: "Pages",
  week_notes: "Notes",
  week_repeats: "Repeats",
  month_pages: "Pages",
  month_notes: "Notes",
  month_completed: "Materials completed",
  month_reading_days: "Days of reading",
};

/** What a ladder counts, to name its value: "12 of 20 notes". */
export const KIND_UNITS: Readonly<Record<AchievementKind, string>> = {
  pages_total: "page",
  materials_completed: "material",
  notes_total: "note",
  repeats_total: "repeat",
  outlines_total: "outline",
  reading_streak: "day",
  notes_streak: "day",
  repeat_streak: "day",
  best_day_pages: "page",
  best_day_notes: "note",
  week_reading_days: "day",
  week_pages: "page",
  week_notes: "note",
  week_repeats: "repeat",
  month_pages: "page",
  month_notes: "note",
  month_completed: "material",
  month_reading_days: "day",
};

const LABELS: Readonly<Record<AchievementKind, (threshold: number) => string>> = {
  pages_total: (threshold) => `${formatNumber(threshold)} pages read`,
  materials_completed: (threshold) => `${plural(threshold, "material")} completed`,
  notes_total: (threshold) => `${plural(threshold, "note")} written`,
  repeats_total: (threshold) => `${plural(threshold, "repeat")} done`,
  outlines_total: (threshold) => `${plural(threshold, "outline")} written`,
  reading_streak: (threshold) => `${formatNumber(threshold)} days of reading in a row`,
  notes_streak: (threshold) => `${formatNumber(threshold)} days of notes in a row`,
  repeat_streak: (threshold) => `${formatNumber(threshold)} days of repeats in a row`,
  best_day_pages: (threshold) => `New best day: ${plural(threshold, "page")}`,
  best_day_notes: (threshold) => `New best day: ${plural(threshold, "note")}`,
  week_reading_days: (threshold) =>
    threshold >= FULL_WEEK_DAYS
      ? "Reading every day of the week"
      : `${formatNumber(threshold)} days of reading this week`,
  week_pages: (threshold) => `${formatNumber(threshold)} pages this week`,
  week_notes: (threshold) => `${plural(threshold, "note")} this week`,
  week_repeats: (threshold) => `${plural(threshold, "repeat")} this week`,
  month_pages: (threshold) => `${formatNumber(threshold)} pages this month`,
  month_notes: (threshold) => `${plural(threshold, "note")} this month`,
  month_completed: (threshold) => `${plural(threshold, "material")} completed this month`,
  month_reading_days: (threshold) => `${formatNumber(threshold)} days of reading this month`,
};

export function achievementLabel(kind: AchievementKind, threshold: number): string {
  // A newer server may send a kind this build does not know.
  const label = (LABELS as Partial<typeof LABELS>)[kind];
  return label ? label(threshold) : "Achievement earned";
}
