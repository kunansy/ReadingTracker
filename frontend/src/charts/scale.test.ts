import { describe, expect, test } from "vitest";

import { labelStep, linearScale, logScale, niceTicks } from "./scale";

describe("niceTicks", () => {
  test.each([
    [0, [0, 1]],
    [-5, [0, 1]],
    [3, [0, 1, 2, 3]],
    [7, [0, 2, 4, 6, 8]],
    [90, [0, 50, 100]],
    [981, [0, 500, 1000]],
    [100, [0, 50, 100]],
    [0.4, [0, 1]],
  ])("covers %d with round steps", (max, ticks) => {
    expect(niceTicks(max)).toEqual(ticks);
  });

  test.each([Infinity, -Infinity, NaN])("%d has no ticks of its own", (max) => {
    expect(niceTicks(max)).toEqual([0, 1]);
  });

  test("never ends below the maximum", () => {
    for (const max of [1, 9, 11, 49, 51, 99, 101, 12_345]) {
      expect(niceTicks(max).at(-1)).toBeGreaterThanOrEqual(max);
    }
  });
});

describe("linearScale", () => {
  test("puts zero at the start and the last tick at the full length", () => {
    const scale = linearScale(90, 200);

    expect(scale.toPosition(0)).toBe(0);
    expect(scale.toPosition(100)).toBe(200);
    expect(scale.toPosition(50)).toBe(100);
  });
});

describe("logScale", () => {
  test("ticks are the powers of ten around the values", () => {
    expect(logScale(104, 45_696, 300).ticks).toEqual([100, 1000, 10_000, 100_000]);
  });

  test("spreads every power of ten evenly", () => {
    const scale = logScale(100, 100_000, 300);

    expect(scale.toPosition(100)).toBe(0);
    expect(scale.toPosition(1000)).toBeCloseTo(100);
    expect(scale.toPosition(100_000)).toBeCloseTo(300);
  });

  test("keeps values below the first tick at the start", () => {
    const scale = logScale(0, 50, 100);

    expect(scale.ticks).toEqual([1, 10, 100]);
    expect(scale.toPosition(0)).toBe(0);
  });

  test("a single value still gets two ticks", () => {
    expect(logScale(10, 10, 100).ticks).toEqual([10, 100]);
  });
});

describe("labelStep", () => {
  test.each([
    [7, 9, 1],
    [30, 9, 4],
    [365, 9, 41],
    [5, 0, 5],
    [0, 9, 1],
  ])("%d labels with room for %d keep every %d", (count, maxLabels, step) => {
    expect(labelStep(count, maxLabels)).toBe(step);
  });
});
