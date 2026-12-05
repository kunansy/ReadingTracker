// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { stripHtml } from "./stripHtml";

describe("stripHtml", () => {
  it("returns the text without the markup", () => {
    expect(stripHtml(" <p>Hello <b>world</b></p> ")).toBe("Hello world");
  });

  it("does not create elements in the page document", () => {
    const created: string[] = [];
    const original = document.createElement.bind(document);
    document.createElement = ((tag: string) => {
      created.push(tag);
      return original(tag);
    }) as typeof document.createElement;

    try {
      stripHtml('<img src="x" onerror="window.hacked = true">text');
    } finally {
      document.createElement = original;
    }

    expect(created).toEqual([]);
  });
});
