import { describe, expect, it } from "vitest";

import { statePath } from "./statePath";

describe("statePath", () => {
  it("returns the path stored in the router state", () => {
    expect(statePath({ from: "/materials/queue?order=asc" }, "/cards")).toBe(
      "/materials/queue?order=asc",
    );
  });

  it.each([null, undefined, "text", {}, { from: 1 }, { from: "" }])(
    "falls back when the state is %j",
    (state) => {
      expect(statePath(state, "/cards")).toBe("/cards");
    },
  );

  it.each(["https://example.com", "//example.com/x", "cards"])(
    "falls back for %s, which is not an in-app path",
    (from) => {
      expect(statePath({ from }, "/cards")).toBe("/cards");
    },
  );
});
