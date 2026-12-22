import { describe, expect, test } from "vitest";

import { staggerStyle } from "./stagger";

describe("staggerStyle", () => {
  test("passes the list position as the --index custom property", () => {
    expect(staggerStyle(3)).toEqual({ "--index": 3 });
  });
});
