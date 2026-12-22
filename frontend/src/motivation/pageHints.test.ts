import { describe, expect, test } from "vitest";

import { logEffect, noteEffect, outlineNudge, readingHint, repeatHeadline } from "./pageHints";
import { overview } from "./testData";

describe("readingHint", () => {
  test("names the pages left and the days they take", () => {
    expect(readingHint(120, 3, "pages")).toBe("120 pages left: 3 days at your pace.");
  });

  test("calls a single day one sitting", () => {
    expect(readingHint(12, 1, "pages")).toBe("12 pages left: one sitting at your pace.");
  });

  test("falls back to one sitting when the days are unknown", () => {
    expect(readingHint(12, null, "lectures")).toBe("12 lectures left: one sitting at your pace.");
  });

  test("uses the singular for one unit", () => {
    expect(readingHint(1, 1, "pages")).toBe("1 page left: one sitting at your pace.");
  });

  test.each([null, undefined, 0, -3])("says nothing when %s is left", (remaining) => {
    expect(readingHint(remaining, 2, "pages")).toBeNull();
  });
});

describe("repeatHeadline", () => {
  test("says nothing when no material is overdue", () => {
    expect(repeatHeadline(0)).toBeNull();
  });

  test("names a single overdue material", () => {
    expect(repeatHeadline(1)).toBe(
      "1 material has waited over a month. Repeat it before it fades.",
    );
  });

  test("counts several overdue materials", () => {
    expect(repeatHeadline(3)).toBe(
      "3 materials have waited over a month. Start with the first one.",
    );
  });
});

describe("outlineNudge", () => {
  test("points at the outline when notes exist without one", () => {
    expect(outlineNudge(14, false)).toBe("14 notes written: the outline is one step away.");
  });

  test("says nothing for an outlined material", () => {
    expect(outlineNudge(14, true)).toBeNull();
  });

  test("says nothing without notes", () => {
    expect(outlineNudge(0, false)).toBeNull();
  });
});

describe("noteEffect", () => {
  test("promises a longer streak", () => {
    const state = overview({ notes_streak: { current: 7, longest: 9 } });
    expect(noteEffect(state)).toBe("This note extends your notes streak to 8 days.");
  });

  test("promises a new streak when there is none", () => {
    expect(noteEffect(overview())).toBe("This note starts a new notes streak.");
  });

  test("says nothing once the day has a note", () => {
    expect(noteEffect(overview({ notes_today: 1 }))).toBeNull();
  });
});

describe("logEffect", () => {
  test("names the pages left to the goal", () => {
    expect(logEffect(overview({ pages_today: 15, pages_goal: 40 }))).toBe(
      "25 pages to today's goal of 40.",
    );
  });

  test("reminds of the streak before the first log of the day", () => {
    const state = overview({ pages_goal: 40, reading_streak: { current: 12, longest: 30 } });
    expect(logEffect(state)).toBe(
      "40 pages to today's goal. Any log keeps the 12-day reading streak.",
    );
  });

  test("reports a goal that is done", () => {
    expect(logEffect(overview({ pages_today: 42, pages_goal: 40 }))).toBe(
      "Today's goal is done: 42 of 40 pages. The rest is a bonus.",
    );
  });

  test("says nothing without a goal", () => {
    expect(logEffect(overview({ pages_goal: 0 }))).toBeNull();
  });
});
