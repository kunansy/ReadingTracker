// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";

import { focusMain } from "./focusMain";

afterEach(() => {
  document.body.replaceChildren();
});

describe("focusMain", () => {
  it("moves the focus to the page", () => {
    const main = document.createElement("main");
    main.tabIndex = -1;
    document.body.append(main);

    focusMain();

    expect(document.activeElement).toBe(main);
  });

  it("leaves the page as it is declared", () => {
    const main = document.createElement("main");
    document.body.append(main);

    focusMain();

    expect(main.hasAttribute("tabindex")).toBe(false);
  });

  it("does nothing without the page", () => {
    focusMain();

    expect(document.activeElement).toBe(document.body);
  });
});
