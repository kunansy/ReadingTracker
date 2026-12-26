// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { noteLine, noteQuery, noteText } from "./noteText";

describe("noteText", () => {
  it("is the text with typography and without markup", () => {
    expect(noteText('**"a"** -> `"b"` and [c](https://example.com)')).toBe('«a» → "b" and c');
  });

  it("keeps an upper index apart from its base", () => {
    expect(noteText("10^9 and 10<sup>25</sup> and `<sup>`")).toBe("10^9 and 10^25 and <sup>");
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

describe("noteLine", () => {
  it("puts the text on one line", () => {
    expect(noteLine("one\ntwo\n\n- three\n- four")).toBe("one two three four");
  });
});

describe("noteQuery", () => {
  it("has no boxes of a task list, unlike the text", () => {
    expect(noteQuery("- [x] one\n- [ ] two").trim()).toBe("one two");
    expect(noteLine("- [x] one\n- [ ] two")).toBe("☑ one ☐ two");
  });

  it("drops the markup and keeps the characters as typed", () => {
    expect(noteQuery('**"a"** -> \\inf\n`x^2` y^2 -- <int> 10<sup>25</sup> z')).toBe(
      '"a" -> \\inf x^2 y^2 -- <int> 10^25 z',
    );
  });
});
