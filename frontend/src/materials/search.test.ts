import { describe, expect, it } from "vitest";

import {
  hasMaterialFilters,
  readCompletedSearch,
  readMaterialSearch,
  readOnlyOutlined,
  toCompletedFilters,
  toMaterialFilters,
  writeMaterialSearch,
} from "./search";

const EMPTY = { material_type: "", tags_query: [], title_query: "", author: "" };

describe("readMaterialSearch", () => {
  it("reads an empty search from an empty URL", () => {
    expect(readMaterialSearch(new URLSearchParams())).toEqual(EMPTY);
  });

  it("reads every filter and splits the tags", () => {
    const params = new URLSearchParams(
      "material_type=book&tags_query=sql+db&title_query=память&author=Кандель",
    );

    expect(readMaterialSearch(params)).toEqual({
      material_type: "book",
      tags_query: ["sql", "db"],
      title_query: "память",
      author: "Кандель",
    });
  });
});

describe("toMaterialFilters", () => {
  it("leaves the empty filters undefined", () => {
    const filters = toMaterialFilters({ ...EMPTY, title_query: "  ", author: " " });

    expect(filters).toEqual({});
    expect(hasMaterialFilters(filters)).toBe(false);
  });

  it("drops an unknown material type", () => {
    expect(toMaterialFilters({ ...EMPTY, material_type: "podcast" }).material_type).toBeUndefined();
  });

  it("trims the texts and joins the tags", () => {
    const filters = toMaterialFilters({
      material_type: "lecture",
      tags_query: ["sql", "db"],
      title_query: " память ",
      author: " Кандель ",
    });

    expect(filters).toEqual({
      material_type: "lecture",
      tags_query: "sql db",
      title_query: "память",
      author: "Кандель",
    });
    expect(hasMaterialFilters(filters)).toBe(true);
  });

  it.each([
    { title_query: "a" },
    { author: "a" },
    { tags_query: ["a"] },
    { material_type: "book" },
  ])("counts a single filter: %o", (part) => {
    expect(hasMaterialFilters(toMaterialFilters({ ...EMPTY, ...part }))).toBe(true);
  });
});

describe("writeMaterialSearch", () => {
  it("writes nothing for an empty search", () => {
    expect(writeMaterialSearch(EMPTY)).toEqual({});
  });

  it("round-trips through the URL", () => {
    const search = {
      material_type: "book",
      tags_query: ["sql", "db"],
      title_query: "память мозг",
      author: "Кандель",
    };

    const params = new URLSearchParams(writeMaterialSearch(search));

    expect(readMaterialSearch(params)).toEqual(search);
  });
});

describe("the outline filter of the completed materials", () => {
  it.each([
    ["is_outlined=true", true],
    ["is_outlined=false", false],
    ["is_outlined=maybe", undefined],
    ["", undefined],
  ])("reads %j as %s", (query, expected) => {
    const search = readCompletedSearch(new URLSearchParams(`title_query=sicp&${query}`));

    expect(toCompletedFilters(search)).toEqual({ title_query: "sicp", is_outlined: expected });
  });
});

describe("readOnlyOutlined", () => {
  it.each([
    ["only_outlined=on", true],
    ["only_outlined=true", true],
    ["only_outlined=false", false],
    ["", false],
  ])("reads %j as %s", (query, expected) => {
    expect(readOnlyOutlined(new URLSearchParams(query))).toBe(expected);
  });
});
