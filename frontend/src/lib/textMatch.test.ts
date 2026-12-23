import { describe, expect, it } from "vitest";

import { findSimilarWords, findSubstrings, type TextRange } from "./textMatch";

const cut = (text: string, ranges: readonly TextRange[]) =>
  ranges.map(({ start, end }) => text.slice(start, end));

describe("findSubstrings", () => {
  it.each([
    { name: "any case", text: "Илья Мутовин", queries: ["мутовин"], expected: ["Мутовин"] },
    {
      name: "every occurrence",
      text: "Rust in rust",
      queries: ["rust"],
      expected: ["Rust", "rust"],
    },
    {
      name: "several queries in the order of the text",
      text: "В поисках памяти",
      queries: ["памят", "поиск"],
      expected: ["поиск", "памят"],
    },
    { name: "overlaps as one", text: "abcdef", queries: ["abcd", "cde"], expected: ["abcde"] },
    { name: "neighbours as one", text: "abcdef", queries: ["ab", "cd"], expected: ["abcd"] },
    { name: "one inside another", text: "abcdef", queries: ["abcde", "bc"], expected: ["abcde"] },
    {
      name: "special characters",
      text: "100% (a+b)",
      queries: ["100%", "(a+"],
      expected: ["100%", "(a+"],
    },
    { name: "nothing", text: "abc", queries: ["x"], expected: [] },
    { name: "nothing for an empty query", text: "abc", queries: [""], expected: [] },
    {
      name: "nothing when lowering shifts the letters",
      text: "İlhan",
      queries: ["lhan"],
      expected: [],
    },
  ])("finds $name", ({ text, queries, expected }) => {
    expect(cut(text, findSubstrings(text, queries))).toEqual(expected);
  });
});

describe("findSimilarWords", () => {
  it.each([
    { query: "тирапия", text: "СХЕМА-ТЕРАПИЯ самостоятельно", expected: ["ТЕРАПИЯ"] },
    { query: "искуство", text: "Искусство вывозить в одиночку", expected: ["Искусство"] },
    { query: "памать", text: "Фунес, чудо памяти", expected: ["памяти"] },
    { query: "памяьт мозг", text: "Память и мозги", expected: ["Память", "мозг"] },
    {
      query: "искуство",
      text: "Искусство ради искусства, Искусство",
      expected: ["Искусство", "Искусство"],
    },
    { query: "вязание", text: "В поисках памяти", expected: [] },
    { query: "%", text: "В поисках памяти", expected: [] },
    { query: "память", text: "", expected: [] },
    { query: "лхан", text: "İlhan лхан", expected: ["лхан"] },
  ])("finds $expected for $query", ({ query, text, expected }) => {
    expect(cut(text, findSimilarWords(text, query))).toEqual(expected);
  });
});
