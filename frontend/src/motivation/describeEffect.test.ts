import { describe, expect, test } from "vitest";

import { completeAction, describeEffect } from "./describeEffect";
import { overview } from "./testData";

describe("describeEffect", () => {
  describe("a note", () => {
    test("that grew the streak reports it", () => {
      const before = overview({ notes_streak: { current: 7, longest: 9 } });
      const after = overview({ notes_streak: { current: 8, longest: 9 }, notes_today: 1 });

      expect(describeEffect("note", before, after)).toEqual({
        message: "Note saved.",
        detail: "Notes streak: 8 days.",
        isBig: false,
      });
    });

    test("that beat the longest streak is big", () => {
      const before = overview({ notes_streak: { current: 9, longest: 9 } });
      const after = overview({ notes_streak: { current: 10, longest: 10 }, notes_today: 1 });

      expect(describeEffect("note", before, after).isBig).toBe(true);
    });

    test("that made the best month is big", () => {
      const best = { month: "2026-03-01", amount: 31 };
      const before = overview({ best_notes_month: best, notes_this_month: 31, notes_today: 1 });
      const after = overview({ best_notes_month: best, notes_this_month: 32, notes_today: 2 });

      expect(describeEffect("note", before, after)).toEqual({
        message: "Note saved.",
        detail: "This is now your best month for notes.",
        isBig: true,
      });
    });

    test("in a month already the best reports the notes of today", () => {
      const best = { month: "2026-12-01", amount: 32 };
      const before = overview({ best_notes_month: best, notes_this_month: 32, notes_today: 1 });
      const after = overview({
        best_notes_month: { ...best, amount: 33 },
        notes_this_month: 33,
        notes_today: 2,
      });

      expect(describeEffect("note", before, after)).toEqual({
        message: "Note saved.",
        detail: "2 notes today.",
        isBig: false,
      });
    });

    test("without the overview before reports the notes of today", () => {
      const after = overview({ notes_streak: { current: 8, longest: 9 }, notes_today: 1 });

      expect(describeEffect("note", undefined, after).detail).toBe("1 note today.");
    });
  });

  describe("a reading session", () => {
    test("reports the pages it added and the goal", () => {
      const before = overview({ pages_today: 10 });
      const after = overview({ pages_today: 35 });

      expect(describeEffect("log", before, after)).toEqual({
        message: "+25 pages.",
        detail: "Daily goal: 35 of 40 pages.",
        isBig: false,
      });
    });

    test("after an overview of the day before counts the pages of today from zero", () => {
      const before = overview({ today: "2026-12-18", pages_today: 45 });
      const after = overview({ today: "2026-12-19", pages_today: 40 });

      expect(describeEffect("log", before, after)).toEqual({
        message: "+40 pages.",
        detail: "Daily goal reached.",
        isBig: true,
      });
    });

    test("that reached the goal is big", () => {
      const before = overview({ pages_today: 35 });
      const after = overview({ pages_today: 40 });

      expect(describeEffect("log", before, after)).toEqual({
        message: "+5 pages.",
        detail: "Daily goal reached.",
        isBig: true,
      });
    });

    test("after the goal was reached reports the streak it grew", () => {
      const before = overview({ pages_goal: 0, reading_streak: { current: 4, longest: 61 } });
      const after = overview({
        pages_goal: 0,
        pages_today: 12,
        reading_streak: { current: 5, longest: 61 },
      });

      expect(describeEffect("log", before, after)).toEqual({
        message: "+12 pages.",
        detail: "Reading streak: 5 days.",
        isBig: false,
      });
    });

    test("past the goal has nothing more to report", () => {
      const before = overview({ pages_today: 50, reading_streak: { current: 5, longest: 61 } });
      const after = overview({ pages_today: 60, reading_streak: { current: 5, longest: 61 } });

      expect(describeEffect("log", before, after)).toEqual({
        message: "+10 pages.",
        detail: null,
        isBig: false,
      });
    });

    test("dated another day adds no pages to today", () => {
      const state = overview({ pages_today: 10 });

      expect(describeEffect("log", state, state).message).toBe("Reading logged.");
    });

    test("without the overview before reports the goal only", () => {
      expect(describeEffect("log", undefined, overview({ pages_today: 10 }))).toEqual({
        message: "Reading logged.",
        detail: "Daily goal: 10 of 40 pages.",
        isBig: false,
      });
    });

    test("of one page is singular", () => {
      const after = overview({ pages_today: 1, pages_goal: 1 });

      expect(describeEffect("log", overview({ pages_goal: 1 }), after).message).toBe("+1 page.");
    });
  });

  describe("a repeat", () => {
    test("that grew the streak reports it", () => {
      const before = overview({ repeat_streak: { current: 1, longest: 4 }, repeat_due: 3 });
      const after = overview({ repeat_streak: { current: 2, longest: 4 }, repeat_due: 2 });

      expect(describeEffect("repeat", before, after)).toEqual({
        message: "Repeat counted.",
        detail: "Repeat streak: 2 days.",
        isBig: false,
      });
    });

    test("that cleared the queue is big", () => {
      const streak = { current: 2, longest: 4 };
      const before = overview({ repeat_streak: streak, repeat_due: 1 });
      const after = overview({ repeat_streak: streak, repeat_due: 0 });

      expect(describeEffect("repeat", before, after)).toEqual({
        message: "Repeat counted.",
        detail: "The repeat queue is clear.",
        isBig: true,
      });
    });

    test("reports what is left in the queue", () => {
      const streak = { current: 2, longest: 4 };
      const before = overview({ repeat_streak: streak, repeat_due: 2 });
      const after = overview({ repeat_streak: streak, repeat_due: 1 });

      expect(describeEffect("repeat", before, after).detail).toBe("1 material left to repeat.");
    });
  });

  test.each([
    ["complete", "Material completed.", true],
    ["complete-to-outline", "Material completed.", true],
    ["outline", "Outline done.", true],
    ["start", "Material started.", false],
    ["card", "Card added.", false],
    ["material", "Material added to the queue.", false],
    ["note-update", "Note updated.", false],
  ] as const)("%s reports «%s»", (action, message, isBig) => {
    expect(describeEffect(action, overview(), overview())).toMatchObject({ message, isBig });
  });

  test("only a material still to be outlined points at its outline", () => {
    expect(describeEffect("complete", overview(), overview()).detail).toBeNull();
    expect(describeEffect("complete-to-outline", overview(), overview()).detail).toBe(
      "Its notes are one step away from an outline.",
    );
  });
});

describe("completeAction", () => {
  test.each([
    [3, false, "complete-to-outline"],
    [3, true, "complete"],
    [0, false, "complete"],
    [0, true, "complete"],
  ] as const)("%i notes, outlined: %s", (notesCount, isOutlined, action) => {
    expect(completeAction(notesCount, isOutlined)).toBe(action);
  });
});
