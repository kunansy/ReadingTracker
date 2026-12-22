import { describe, expect, test } from "vitest";

import { progressRatio } from "./progressRatio";

describe("progressRatio", () => {
  test.each([
    [35, 40, 0.875],
    [0, 40, 0],
    [40, 40, 1],
    [80, 40, 1],
    [Number.POSITIVE_INFINITY, 40, 1],
    [-5, 40, 0],
    [10, 0, 0],
    [10, -3, 0],
    [Number.NaN, 40, 0],
    [10, Number.NaN, 0],
  ])("%d of %d is %d", (value, max, expected) => {
    expect(progressRatio(value, max)).toBe(expected);
  });
});
