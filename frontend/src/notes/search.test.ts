import { describe, expect, it } from "vitest";

import { notesSearchOptions, readNotesSearch } from "./search";

function read(query: string) {
  return readNotesSearch(new URLSearchParams(query));
}

function keyOf(query: string, cursor?: string) {
  return notesSearchOptions(read(query), cursor, "asc").queryKey[2];
}

describe("readNotesSearch", () => {
  it("reads every parameter", () => {
    expect(read("material_id=m&chapter=2&query=lsm&tags_query=db&mode=semantic")).toEqual({
      materialId: "m",
      chapter: "2",
      query: "lsm",
      tagsQuery: "db",
      mode: "semantic",
    });
  });

  it("tells the notes without a chapter from the notes of every chapter", () => {
    expect(read("material_id=m&chapter=").chapter).toBe("");
    expect(read("material_id=m").chapter).toBeNull();
  });

  it("ignores a chapter without a material and a mode without a query", () => {
    expect(read("chapter=2&mode=hybrid")).toMatchObject({ chapter: null, mode: "fulltext" });
  });

  it("falls back to the search by words for an unknown mode", () => {
    expect(read("query=lsm&mode=toString").mode).toBe("fulltext");
  });
});

describe("notesSearchOptions", () => {
  it("pages and orders a list", () => {
    expect(keyOf("query=lsm", "token")).toMatchObject({
      nextToken: "token",
      order: "asc",
      pageSize: 10,
      rankedMode: undefined,
    });
  });

  it("asks for a ranking without a cursor and an order", () => {
    expect(keyOf("query=lsm&mode=hybrid", "token")).toMatchObject({
      nextToken: undefined,
      order: undefined,
      pageSize: 20,
      rankedMode: "hybrid",
    });
  });
});
