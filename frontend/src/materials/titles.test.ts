import { describe, expect, it } from "vitest";

import { sortTitles } from "./titles";

describe("sortTitles", () => {
  it("puts the ids in the order of the titles, in any alphabet and case", () => {
    const byId = { 1: "Ёлка", 2: "sicp", 3: "Жизнь", 4: "Refactoring", 5: "Дом" };

    const titles = sortTitles(byId);

    expect(titles.ids).toEqual(["4", "2", "5", "1", "3"]);
    expect(titles.byId).toBe(byId);
  });

  it("gives no ids without titles", () => {
    expect(sortTitles({}).ids).toEqual([]);
  });
});
