import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";

import type { NotesGraph } from "../../api/schema";
import { nodeSize, type Point } from "./elements";

interface LayoutNode extends SimulationNodeDatum {
  id: string;
  size: number;
}

const TICKS = 300;
/** Fewer steps, each a longer one: a big graph needs seconds for 300 of them. */
const BIG_GRAPH_TICKS = 120;
const BIG_GRAPH_NOTES = 500;
/** The browser gets the thread back this often: the page answers while a big graph is laid out. */
const SLICE_MS = 24;
const LINK_LENGTH = 130;
const REPULSION = -420;
const REPULSION_REACH = 1600;
const LABEL_GAP = 52;
const PULL_TO_CENTRE = 0.06;

function createSimulation(graph: NotesGraph, aspect: number) {
  const nodes = graph.nodes.map((node): LayoutNode => ({ id: node.note_id, size: nodeSize(node) }));
  const links = graph.edges.map(({ source, target }): SimulationLinkDatum<LayoutNode> => ({
    source,
    target,
  }));
  const ticks = nodes.length > BIG_GRAPH_NOTES ? BIG_GRAPH_TICKS : TICKS;
  const simulation = forceSimulation(nodes);
  simulation
    .alphaDecay(1 - simulation.alphaMin() ** (1 / ticks))
    .force(
      "link",
      forceLink<LayoutNode, SimulationLinkDatum<LayoutNode>>(links)
        .id(({ id }) => id)
        .distance(LINK_LENGTH),
    )
    .force("charge", forceManyBody().strength(REPULSION).distanceMax(REPULSION_REACH))
    .force(
      "collide",
      forceCollide<LayoutNode>(({ size }) => size / 2 + LABEL_GAP),
    )
    .force("x", forceX().strength(PULL_TO_CENTRE / aspect))
    .force("y", forceY().strength(PULL_TO_CENTRE * aspect))
    .stop();
  return { simulation, ticks };
}

/**
 * Places the notes: the same graph always comes out the same, d3-force has no real randomness.
 * `aspect` is the width of the frame to its height. Returns a function that gives the layout up.
 */
export function layOut(
  graph: NotesGraph,
  aspect: number,
  onDone: (positions: ReadonlyMap<string, Point>) => void,
): () => void {
  const { simulation, ticks } = createSimulation(graph, aspect);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let ticksLeft = ticks;

  const run = () => {
    const sliceEnd = performance.now() + SLICE_MS;
    while (ticksLeft > 0) {
      simulation.tick();
      ticksLeft -= 1;
      if (performance.now() > sliceEnd) {
        timer = setTimeout(run);
        return;
      }
    }
    onDone(new Map(simulation.nodes().map(({ id, x = 0, y = 0 }) => [id, { x, y }])));
  };
  run();

  return () => clearTimeout(timer);
}
