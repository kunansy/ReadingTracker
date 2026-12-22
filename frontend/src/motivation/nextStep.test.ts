import { describe, expect, test } from "vitest";

import { EVENING_HOUR, nearestMilestone, nextStep, notesStep } from "./nextStep";
import { achievements, ladder, overview } from "./testData";

const MORNING = 9;
const EVENING = EVENING_HOUR;

describe("nextStep", () => {
  test("a quiet day suggests the note that starts a streak", () => {
    expect(nextStep(overview(), undefined, MORNING)).toEqual({
      text: "One note today starts a new streak.",
      to: "/notes/add",
      tone: "start",
    });
  });

  describe("a streak at risk", () => {
    const atRisk = overview({ reading_streak: { current: 12, longest: 61 } });

    test("is named in the evening", () => {
      expect(nextStep(atRisk, undefined, EVENING)).toEqual({
        text: "Reading streak of 12 days is at risk: a few pages today keep it.",
        to: "/reading_logs/add",
        tone: "risk",
      });
    });

    test("is not named before the evening", () => {
      expect(nextStep(atRisk, undefined, EVENING - 1).tone).not.toBe("risk");
    });

    test("is not at risk once something is done today", () => {
      const safe = overview({ reading_streak: { current: 12, longest: 61 }, pages_today: 5 });

      expect(nextStep(safe, undefined, EVENING).tone).not.toBe("risk");
    });

    test("the longest of the streaks at risk is named", () => {
      const both = overview({
        reading_streak: { current: 3, longest: 61 },
        notes_streak: { current: 8, longest: 9 },
        repeat_streak: { current: 2, longest: 4 },
      });

      expect(nextStep(both, undefined, EVENING)).toEqual({
        text: "Notes streak of 8 days is at risk: one note today keeps it.",
        to: "/notes/add",
        tone: "risk",
      });
    });

    test("a repeat streak is saved by a repeat", () => {
      const repeat = overview({ repeat_streak: { current: 1, longest: 4 } });

      expect(nextStep(repeat, undefined, EVENING)).toEqual({
        text: "Repeat streak of 1 day is at risk: one repeat today keeps it.",
        to: "/materials/repeat",
        tone: "risk",
      });
    });

    test("comes before a material close to its end", () => {
      const both = overview({
        notes_streak: { current: 2, longest: 9 },
        closest_material: { material_id: "m-1", title: "Dune", remaining_pages: 3 },
      });

      expect(nextStep(both, undefined, EVENING).tone).toBe("risk");
    });
  });

  describe("a material close to its end", () => {
    const material = { material_id: "m-1", title: "Dune", remaining_pages: 12 };

    test("is worth finishing when a usual day covers it", () => {
      expect(nextStep(overview({ closest_material: material }), undefined, MORNING)).toEqual({
        text: "12 pages left in «Dune»: finish it today.",
        to: "/reading_logs/add?material_id=m-1",
        tone: "goal",
      });
    });

    test("the pages of the goal are the limit, inclusive", () => {
      const atLimit = overview({ closest_material: { ...material, remaining_pages: 40 } });
      const beyond = overview({ closest_material: { ...material, remaining_pages: 41 } });

      expect(nextStep(atLimit, undefined, MORNING).tone).toBe("goal");
      expect(nextStep(beyond, undefined, MORNING).tone).toBe("start");
    });

    test("without a goal yet, 30 pages are the limit", () => {
      const noGoal = { pages_goal: 0 };
      const atLimit = overview({
        ...noGoal,
        closest_material: { ...material, remaining_pages: 30 },
      });
      const beyond = overview({
        ...noGoal,
        closest_material: { ...material, remaining_pages: 31 },
      });

      expect(nextStep(atLimit, undefined, MORNING).tone).toBe("goal");
      expect(nextStep(beyond, undefined, MORNING).tone).toBe("start");
    });

    test("one page is singular", () => {
      const last = overview({ closest_material: { ...material, remaining_pages: 1 } });

      expect(nextStep(last, undefined, MORNING).text).toBe(
        "1 page left in «Dune»: finish it today.",
      );
    });
  });

  describe("the goal of the day", () => {
    test("is named once the day has started and the goal is not reached", () => {
      expect(nextStep(overview({ pages_today: 25 }), undefined, MORNING)).toEqual({
        text: "15 more pages to today's goal of 40.",
        to: "/reading_logs/add",
        tone: "goal",
      });
    });

    test.each([40, 55])("is not named with %i pages read", (pages) => {
      expect(nextStep(overview({ pages_today: pages }), undefined, MORNING).tone).toBe("start");
    });
  });

  describe("a milestone in reach", () => {
    test("is named with what is left to it", () => {
      const state = achievements({
        ladders: [ladder({ kind: "notes_total", value: 3359, next_threshold: 3360 })],
      });

      expect(nextStep(overview(), state, MORNING)).toEqual({
        text: "1 more note to the milestone: 3,360 notes written.",
        to: "/notes/add",
        tone: "goal",
      });
    });

    test.each([
      ["notes_total", 3, "/notes/add"],
      ["materials_completed", 2, "/materials/reading"],
      ["repeats_total", 2, "/materials/repeat"],
      ["outlines_total", 1, "/materials/completed"],
      ["pages_total", 80, "/reading_logs/add"],
    ] as const)("%s is in reach up to %i away", (kind, reach, to) => {
      const inReach = achievements({
        ladders: [ladder({ kind, value: 1000 - reach, next_threshold: 1000 })],
      });
      const beyond = achievements({
        ladders: [ladder({ kind, value: 1000 - reach - 1, next_threshold: 1000 })],
      });

      expect(nextStep(overview(), inReach, MORNING)).toMatchObject({ to, tone: "goal" });
      expect(nextStep(overview(), beyond, MORNING).tone).toBe("start");
    });

    test("streaks and records are not milestones to reach for", () => {
      const state = achievements({
        ladders: [
          ladder({ kind: "reading_streak", value: 6, next_threshold: 7 }),
          ladder({ kind: "best_day_pages", value: 305, next_threshold: 306 }),
        ],
      });

      expect(nextStep(overview(), state, MORNING).tone).toBe("start");
    });

    test("a value already at the threshold is not in reach", () => {
      const state = achievements({
        ladders: [ladder({ kind: "notes_total", value: 10, next_threshold: 10 })],
      });

      expect(nextStep(overview(), state, MORNING).tone).toBe("start");
    });
  });

  describe("a record in reach", () => {
    test("a streak one day short of the longest is two days away", () => {
      const close = overview({ reading_streak: { current: 60, longest: 61 }, pages_today: 50 });

      expect(nextStep(close, undefined, MORNING)).toEqual({
        text: "2 more days to beat your longest reading streak of 61 days.",
        to: "/reading_logs/add",
        tone: "compare",
      });
    });

    test("the longest streak already extended today has nothing left to beat", () => {
      const record = overview({ reading_streak: { current: 61, longest: 61 }, pages_today: 50 });

      expect(nextStep(record, undefined, MORNING).tone).toBe("start");
    });

    test("three days away is not in reach", () => {
      const far = overview({ reading_streak: { current: 59, longest: 61 }, pages_today: 50 });

      expect(nextStep(far, undefined, MORNING).tone).toBe("start");
    });

    test("no running streak has no record in reach", () => {
      const none = overview({ notes_streak: { current: 0, longest: 1 } });

      expect(nextStep(none, undefined, MORNING).tone).toBe("start");
    });
  });

  describe("the best month for notes", () => {
    const best = { month: "2026-03-01", amount: 31 };

    test("is in reach up to five notes away", () => {
      const close = overview({ best_notes_month: best, notes_this_month: 27 });

      expect(nextStep(close, undefined, MORNING)).toEqual({
        text: "5 more notes to make this your best month for notes.",
        to: "/notes/add",
        tone: "compare",
      });
    });

    test("is not named more than five notes away", () => {
      const far = overview({ best_notes_month: best, notes_this_month: 26 });

      expect(nextStep(far, undefined, MORNING).tone).toBe("start");
    });

    test("is not named once this month is the best one", () => {
      const leading = overview({
        today: "2026-12-19",
        best_notes_month: { month: "2026-12-01", amount: 32 },
        notes_this_month: 32,
      });

      expect(nextStep(leading, undefined, MORNING).tone).toBe("start");
    });
  });

  describe("a week better than the one before", () => {
    test("is reported without a step", () => {
      const better = overview({ pages_last_7_days: 260, pages_previous_7_days: 200 });

      expect(nextStep(better, undefined, MORNING)).toEqual({
        text: "30% more pages than the week before: keep the pace.",
        to: null,
        tone: "compare",
      });
    });

    test.each([
      [200, 200],
      [150, 200],
      [150, 0],
    ])("%i pages after %i are not reported", (last, previous) => {
      const week = overview({ pages_last_7_days: last, pages_previous_7_days: previous });

      expect(nextStep(week, undefined, MORNING).tone).toBe("start");
    });
  });

  describe("the repeat queue", () => {
    test("is named when materials wait", () => {
      expect(nextStep(overview({ repeat_due: 3 }), undefined, MORNING)).toEqual({
        text: "3 materials wait for a repeat for over a month.",
        to: "/materials/repeat",
        tone: "repeat",
      });
    });

    test("one material waits", () => {
      expect(nextStep(overview({ repeat_due: 1 }), undefined, MORNING).text).toBe(
        "1 material waits for a repeat for over a month.",
      );
    });
  });
});

describe("notesStep", () => {
  test("notes of today report the streak", () => {
    const today = overview({ notes_today: 2, notes_streak: { current: 4, longest: 9 } });

    expect(notesStep(today)).toBe("2 notes today: the streak stands at 4 days.");
  });

  test("a running streak grows with a note today", () => {
    const running = overview({ notes_streak: { current: 4, longest: 9 } });

    expect(notesStep(running)).toBe("One note today makes it 5 days in a row.");
  });

  test("no streak starts with a note today", () => {
    expect(notesStep(overview())).toBe("One note today starts a new streak.");
  });
});

describe("nearestMilestone", () => {
  test("picks the total with the largest share of the way made", () => {
    const state = achievements({
      ladders: [
        ladder({
          kind: "pages_total",
          value: 69_182,
          last_threshold: 69_000,
          next_threshold: 70_000,
        }),
        ladder({ kind: "notes_total", value: 3359, last_threshold: 3350, next_threshold: 3360 }),
      ],
    });

    expect(nearestMilestone(state)).toEqual({ label: "3,360 notes written", left: 1 });
  });

  test("counts the way from zero before the first threshold", () => {
    const state = achievements({
      ladders: [ladder({ kind: "pages_total", value: 60, next_threshold: 100 })],
    });

    expect(nearestMilestone(state)).toEqual({ label: "100 pages read", left: 40 });
  });

  test("skips streaks and records: only totals always grow", () => {
    const state = achievements({
      ladders: [
        ladder({ kind: "reading_streak", value: 13, last_threshold: 10, next_threshold: 14 }),
      ],
    });

    expect(nearestMilestone(state)).toBeNull();
  });

  test("returns nothing without ladders", () => {
    expect(nearestMilestone(achievements())).toBeNull();
  });
});
