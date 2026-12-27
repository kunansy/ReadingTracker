import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { renderAt } from "../../test/api";
import { graphNode } from "../../test/noteGraph";
import { NoteGraph } from "./NoteGraph";

const module = vi.hoisted(() => ({ isBroken: true }));

vi.mock("./graphView", () => ({
  get startGraph() {
    if (module.isBroken) {
      throw new Error("Failed to fetch dynamically imported module");
    }
    return () => () => {};
  },
}));

afterEach(cleanup);

it("tells that the drawing code is not loaded and loads it on retry", async () => {
  const graph = { nodes: [graphNode({ note_id: "1" })], edges: [] };
  renderAt(<NoteGraph graph={graph} title="Notes graph" />, "/");
  expect((await screen.findByRole("alert")).textContent).toBe(
    "Failed to load the graph: Failed to fetch dynamically imported module",
  );

  module.isBroken = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));

  expect(await screen.findByRole("group", { name: "Notes graph" })).toBeTruthy();
});
