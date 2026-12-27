import { describe, expect, it } from "vitest";

import { fromOptionValue, toOptionValue } from "./chapters";

describe("chapter option values", () => {
  it.each([null, "", "1", "chapter:1", "Введение"])("keeps %j", (chapter) => {
    expect(fromOptionValue(toOptionValue(chapter))).toBe(chapter);
  });
});
