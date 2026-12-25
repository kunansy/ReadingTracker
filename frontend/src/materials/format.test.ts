import { describe, expect, it } from "vitest";

import { rereadActionLabel, rereadDoneLabel, timesLabel } from "./format";

describe("rereadActionLabel", () => {
  it.each([
    ["book", "Re-read"],
    ["article", "Re-read"],
    ["lecture", "Re-watch"],
    ["course", "Re-watch"],
    ["audiobook", "Re-listen"],
  ] as const)("calls going through a %s again %s", (materialType, label) => {
    expect(rereadActionLabel(materialType)).toBe(label);
  });
});

describe("rereadDoneLabel", () => {
  it.each([
    ["book", "Re-read"],
    ["article", "Re-read"],
    ["lecture", "Re-watched"],
    ["course", "Re-watched"],
    ["audiobook", "Re-listened"],
  ] as const)("says a %s was gone through again as %s", (materialType, label) => {
    expect(rereadDoneLabel(materialType)).toBe(label);
  });
});

describe("timesLabel", () => {
  it("counts one time in the singular", () => {
    expect(timesLabel(1)).toBe("1 time");
  });

  it("counts several times in the plural", () => {
    expect(timesLabel(3)).toBe("3 times");
  });
});
