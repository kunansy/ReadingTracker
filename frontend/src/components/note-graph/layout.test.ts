import { afterEach, describe, expect, it, vi } from "vitest";

import { graphNode } from "../../test/noteGraph";
import type { Point } from "./elements";
import { layOut } from "./layout";

const GRAPH = {
  nodes: ["1", "2", "3", "4"].map((note_id) => graphNode({ note_id })),
  edges: [
    { source: "1", target: "2" },
    { source: "3", target: "2" },
  ],
};

function positionsOf(graph: typeof GRAPH, aspect = 1): Promise<ReadonlyMap<string, Point>> {
  return new Promise((resolve) => {
    layOut(graph, aspect, resolve);
  });
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("layOut", () => {
  it("places the same graph the same way every time", async () => {
    const first = await positionsOf(GRAPH);

    expect(Array.from(first.keys())).toEqual(["1", "2", "3", "4"]);
    expect(await positionsOf(GRAPH)).toEqual(first);
  });

  it("keeps the notes apart", async () => {
    const points = Array.from((await positionsOf(GRAPH)).values());

    for (const [index, a] of points.entries()) {
      for (const b of points.slice(index + 1)) {
        expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(80);
      }
    }
  });

  it("leaves the graph it is given as it was", async () => {
    const before = structuredClone(GRAPH);

    await positionsOf(GRAPH);

    expect(GRAPH).toEqual(before);
  });

  it("gives the thread back between the steps of a slow layout, and can be given up", () => {
    vi.useFakeTimers();
    // Every look at the clock finds that the time of the slice is over.
    let now = 0;
    vi.spyOn(performance, "now").mockImplementation(() => (now += 1000));
    const onDone = vi.fn();
    const onGivenUp = vi.fn();

    layOut(GRAPH, 1, onDone);
    const giveUp = layOut(GRAPH, 1, onGivenUp);
    expect(onDone).not.toHaveBeenCalled();
    giveUp();
    vi.runAllTimers();

    expect(onDone).toHaveBeenCalledOnce();
    expect(onGivenUp).not.toHaveBeenCalled();
  });
});
