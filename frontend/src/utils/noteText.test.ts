// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { noteQuery, noteText } from "./noteText";

describe("noteText", () => {
  it("is the text with typography and without markup", () => {
    expect(noteText('**"a"** -> `"b"` and [c](https://example.com)')).toBe('«a» → "b" and c');
  });

  it("shows the source of a formula", () => {
    expect(noteText(String.raw`10^9 and $10^{25}$ and $$\frac{a}{b}$$`)).toBe(
      String.raw`10^9 and $10^{25}$ and $$\frac{a}{b}$$`,
    );
  });

  it("keeps what looks like HTML", () => {
    expect(noteText("vector<int> & <ip>")).toBe("vector<int> & <ip>");
  });

  it.each([
    ["paragraphs", "one\n\ntwo"],
    ["lines", "one\ntwo"],
    ["headings", "# one\ntwo"],
    ["list items", "- one\n- two"],
    ["nested items", "- one\n  - two"],
    ["loose items", "1. one\n\n2. two"],
    ["quotes", "> one\n\ntwo"],
    ["lines of a quote", "> one\n> two"],
    ["cells", "| one | two |\n|---|---|"],
    ["rows", "| one |\n|---|\n| two |"],
    ["code blocks", "one\n```\ntwo\n```"],
    ["rules", "one\n\n---\ntwo"],
    ["block formulas", "one\n$$\nx\n$$\ntwo"],
  ])("does not glue the words of %s together", (_name, src) => {
    expect(
      noteText(src)
        .split(/\s+/)
        .filter((word) => ["one", "two"].includes(word)),
    ).toEqual(["one", "two"]);
  });
});

describe("noteQuery", () => {
  it("puts the text on one line", () => {
    expect(noteQuery("one\ntwo\n\n- three\n- four")).toBe("one two three four");
  });

  it("has no boxes of a task list, unlike the text", () => {
    expect(noteQuery("- [x] one\n- [ ] two")).toBe("one two");
    expect(noteText("- [x] one\n- [ ] two")).toMatch(/^☑ one\s+☐ two$/);
  });

  it("drops the markup and keeps the characters as typed", () => {
    expect(noteQuery('**"a"** -> \\inf\n`x^2` y^2 -- <int> z')).toBe(
      '"a" -> \\inf x^2 y^2 -- <int> z',
    );
  });

  it("drops the marks of a hit that ends in a formula", () => {
    expect(noteQuery("about **mass $m**$ is")).toBe("about mass $m$ is");
  });

  it("drops the marks of a search hit in a formula", () => {
    expect(noteQuery("**mass** $10^{**25**}$ and `a ** b ** c`")).toBe(
      "mass $10^{25}$ and a ** b ** c",
    );
  });
});
