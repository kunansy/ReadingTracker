// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

import { stripHtml } from "./stripHtml";

describe("stripHtml", () => {
  it("returns the text without the markup", () => {
    expect(stripHtml(" <p>Hello <b>world</b></p> ")).toBe("Hello world");
  });

  it("does not create elements in the page document", () => {
    const createElement = vi.spyOn(document, "createElement");

    stripHtml('<img src="x" onerror="window.hacked = true">text');

    expect(createElement).not.toHaveBeenCalled();
    createElement.mockRestore();
  });
});
