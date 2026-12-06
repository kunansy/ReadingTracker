// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { formText } from "./formText";

describe("formText", () => {
  it("returns the text of the field", () => {
    const data = new FormData();
    data.set("query", " dune ");

    expect(formText(data, "query")).toBe(" dune ");
  });

  it("returns an empty string for a missing field", () => {
    expect(formText(new FormData(), "query")).toBe("");
  });

  it("returns an empty string for a file", () => {
    const data = new FormData();
    data.set("query", new File(["x"], "x.txt"));

    expect(formText(data, "query")).toBe("");
  });
});
