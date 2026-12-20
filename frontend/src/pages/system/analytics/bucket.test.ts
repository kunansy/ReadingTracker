import { describe, expect, test } from "vitest";

import type { TrendDay } from "../../../api/schema";
import { addDays } from "../../../charts/format";
import { bucketDays } from "./bucket";

const LAST_DAY = "2026-12-19";

function days(count: number, completedAt: readonly number[] = []): TrendDay[] {
  return Array.from({ length: count }, (_, index) => ({
    date: addDays(LAST_DAY, index - count + 1),
    amount: 1,
    has_completion: completedAt.includes(index),
  }));
}

describe("bucketDays", () => {
  test("a short span keeps a bar for every day", () => {
    const { granularity, bars } = bucketDays(days(30, [29]));

    expect(granularity).toBe("day");
    expect(bars).toHaveLength(30);
    expect(bars.at(-1)).toEqual({
      key: LAST_DAY,
      label: "Dec 19",
      title: "Dec 19, 2026",
      value: 1,
      isHighlighted: true,
    });
  });

  test("45 days are still daily, 46 turn weekly", () => {
    expect(bucketDays(days(45)).granularity).toBe("day");
    expect(bucketDays(days(46)).granularity).toBe("week");
  });

  test("weeks are counted from the last day, the partial one comes first", () => {
    const { bars } = bucketDays(days(90, [0]));

    expect(bars).toHaveLength(13);
    expect(bars.map((bar) => bar.value)).toEqual([6, ...Array<number>(12).fill(7)]);
    expect(bars.at(-1)?.title).toBe("Dec 13 – Dec 19, 2026");
    expect(bars[0]?.isHighlighted).toBe(true);
    expect(bars[1]?.isHighlighted).toBe(false);
    expect(bars.reduce((total, bar) => total + bar.value, 0)).toBe(90);
  });

  test("a week of one day is named by that day", () => {
    const { bars } = bucketDays(days(50));

    expect(bars[0]?.value).toBe(1);
    expect(bars[0]?.title).toBe("Oct 31, 2026");
  });

  test("a span over 400 days turns monthly", () => {
    const { granularity, bars } = bucketDays(days(401, [400]));

    expect(granularity).toBe("month");
    expect(bars.at(-1)).toEqual({
      key: "2026-12",
      label: "Dec",
      title: "Dec 2026",
      value: 19,
      isHighlighted: true,
    });
    expect(bars.reduce((total, bar) => total + bar.value, 0)).toBe(401);
  });

  test("no days give no bars", () => {
    expect(bucketDays([])).toEqual({ granularity: "day", bars: [] });
  });
});
