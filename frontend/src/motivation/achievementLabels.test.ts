import { describe, expect, test } from "vitest";

import type { AchievementKind } from "../api/schema";
import { achievementLabel, KIND_TITLES, KIND_UNITS } from "./achievementLabels";

describe("achievementLabel", () => {
  test.each([
    ["pages_total", 70_000, "70,000 pages read"],
    ["materials_completed", 1, "1 material completed"],
    ["materials_completed", 1050, "1,050 materials completed"],
    ["notes_total", 3360, "3,360 notes written"],
    ["repeats_total", 745, "745 repeats done"],
    ["outlines_total", 1, "1 outline written"],
    ["reading_streak", 30, "30 days of reading in a row"],
    ["notes_streak", 7, "7 days of notes in a row"],
    ["repeat_streak", 3, "3 days of repeats in a row"],
    ["best_day_pages", 307, "New best day: 307 pages"],
    ["best_day_notes", 1, "New best day: 1 note"],
    ["week_reading_days", 5, "5 days of reading this week"],
    ["week_reading_days", 7, "Reading every day of the week"],
    ["week_pages", 350, "350 pages this week"],
    ["week_notes", 1, "1 note this week"],
    ["week_repeats", 3, "3 repeats this week"],
    ["month_pages", 1500, "1,500 pages this month"],
    ["month_notes", 10, "10 notes this month"],
    ["month_completed", 35, "35 materials completed this month"],
    ["month_reading_days", 31, "31 days of reading this month"],
  ] as const)("%s of %i", (kind, threshold, label) => {
    expect(achievementLabel(kind, threshold)).toBe(label);
  });

  test("every kind has a title and a unit", () => {
    const kinds = Object.keys(KIND_TITLES) as AchievementKind[];

    expect(kinds).toHaveLength(18);
    expect(Object.keys(KIND_UNITS).sort()).toEqual([...kinds].sort());
  });
});
