// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { isInteractiveTarget } from "./isInteractiveTarget";

function build(html: string): HTMLElement {
  const root = document.createElement("div");
  root.innerHTML = html;
  return root;
}

describe("isInteractiveTarget", () => {
  it.each([
    ['<a href="/x"><span id="t">x</span></a>'],
    ['<button><span id="t">x</span></button>'],
    ['<form><p id="t">x</p></form>'],
    ['<input id="t" />'],
    ['<label><span id="t">x</span></label>'],
  ])("is true inside %s", (html) => {
    expect(isInteractiveTarget(build(html).querySelector("#t"))).toBe(true);
  });

  it("is false for plain content", () => {
    expect(isInteractiveTarget(build('<p id="t">x</p>').querySelector("#t"))).toBe(false);
  });

  it("is false for a target that is not an element", () => {
    expect(isInteractiveTarget(null)).toBe(false);
    expect(isInteractiveTarget(window)).toBe(false);
  });
});
