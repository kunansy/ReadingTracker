import { describe, expect, it } from "vitest";

import { materialParser } from "./parser";

describe("materialParser", () => {
  it.each([
    ["https://habr.com/ru/articles/1/", "habr"],
    ["https://www.habr.com/ru/companies/x/articles/1/", "habr"],
    ["https://www.youtube.com/watch?v=abc", "youtube"],
    ["https://youtu.be/abc", "youtube"],
    ["https://m.youtube.com/watch?v=abc", "youtube"],
  ])("recognises %s as %s", (url, parser) => {
    expect(materialParser(url)).toBe(parser);
  });

  it.each([
    ["https://example.com/habr"],
    ["https://nothabr.com/x"],
    ["https://youtube.com.evil.test/watch"],
    ["ftp://habr.com/x"],
    ["not a url"],
    [""],
  ])("recognises no parser for %s", (url) => {
    expect(materialParser(url)).toBeNull();
  });
});
