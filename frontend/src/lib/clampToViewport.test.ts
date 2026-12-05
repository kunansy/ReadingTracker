import { describe, expect, test } from "vitest";

import { clampToViewport } from "./clampToViewport";

const VIEWPORT = { width: 400, height: 800 };
const BOX = { width: 150, height: 100 };

describe("clampToViewport", () => {
  test("keeps a point that already fits", () => {
    expect(clampToViewport({ x: 100, y: 200 }, BOX, VIEWPORT)).toEqual({ x: 100, y: 200 });
  });

  test("pulls the box back from the right and bottom edges", () => {
    expect(clampToViewport({ x: 390, y: 790 }, BOX, VIEWPORT)).toEqual({ x: 242, y: 692 });
  });

  test("keeps a margin at the left and top edges", () => {
    expect(clampToViewport({ x: -5, y: 0 }, BOX, VIEWPORT)).toEqual({ x: 8, y: 8 });
  });

  test("pins a box wider than the viewport to the left margin", () => {
    expect(clampToViewport({ x: 50, y: 50 }, { width: 500, height: 100 }, VIEWPORT).x).toBe(8);
  });
});
