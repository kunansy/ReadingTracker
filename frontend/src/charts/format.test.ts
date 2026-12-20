import { describe, expect, test } from "vitest";

import {
  addDays,
  formatDay,
  formatFullDay,
  formatMonth,
  formatNumber,
  formatShortMonth,
  formatTick,
  parseDay,
  plural,
  toIsoDay,
  wholePercent,
} from "./format";

describe("dates", () => {
  test("a day is read in UTC whatever the time zone", () => {
    expect(parseDay("2026-12-19").toISOString()).toBe("2026-12-19T00:00:00.000Z");
    expect(parseDay("2026-12-19T23:30:00+03:00").toISOString()).toBe("2026-12-19T00:00:00.000Z");
  });

  test("addDays crosses months and years", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
    expect(toIsoDay(parseDay("2026-01-05"))).toBe("2026-01-05");
  });

  test("formats", () => {
    expect(formatDay("2026-12-09")).toBe("Dec 9");
    expect(formatFullDay("2026-12-09")).toBe("Dec 9, 2026");
    expect(formatMonth("2026-03-01")).toBe("Mar 2026");
    expect(formatShortMonth("2026-03-01")).toBe("Mar");
  });
});

describe("numbers", () => {
  test("formatNumber groups thousands and keeps two decimals", () => {
    expect(formatNumber(68_887)).toBe("68,887");
    expect(formatNumber(1.875)).toBe("1.88");
  });

  test("formatTick turns compact from ten thousand", () => {
    expect(formatTick(9_999)).toBe("9,999");
    expect(formatTick(10_000)).toBe("10K");
    expect(formatTick(1_500_000)).toBe("1.5M");
  });

  test("plural picks the form by the count", () => {
    expect(plural(1, "day")).toBe("1 day");
    expect(plural(0, "day")).toBe("0 days");
    expect(plural(2, "person", "people")).toBe("2 people");
  });
});

describe("a date that is not one", () => {
  test("is shown as it came instead of failing the chart", () => {
    expect(formatDay("soon")).toBe("soon");
    expect(formatFullDay("")).toBe("");
    expect(formatMonth("2026-13-45")).toBe("2026-13-45");
    expect(formatShortMonth("soon")).toBe("soon");
    expect(addDays("soon", 3)).toBe("soon");
  });
});

describe("wholePercent", () => {
  test.each([
    [0, 640, 0],
    [320, 640, 50],
    [47, 111, 42],
    [639, 640, 99],
    [1997, 2000, 99],
    [1, 2000, 1],
    [640, 640, 100],
    [700, 640, 100],
    [5, 0, 0],
  ])("%d of %d is %d%%", (part, total, percent) => {
    expect(wholePercent(part, total)).toBe(percent);
  });
});
