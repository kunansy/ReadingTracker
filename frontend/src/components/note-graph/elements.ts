import type { ElementDefinition } from "cytoscape";

import type { GraphNode, NotesGraph } from "../../api/schema";

/** The tokens `--chart-series-1` … `--chart-series-5`. */
export const SERIES_COLORS = [1, 2, 3, 4, 5] as const;
export const NODE_SHAPES = ["ellipse", "diamond", "rectangle", "triangle", "hexagon"] as const;

export type SeriesColor = (typeof SERIES_COLORS)[number];
export type NodeShape = (typeof NODE_SHAPES)[number];

export interface Point {
  x: number;
  y: number;
}

export interface GraphMaterial {
  materialId: string;
  title: string;
  notesCount: number;
  color: SeriesColor;
  shape: NodeShape;
}

const MIN_NODE_SIZE = 16;
const MAX_NODE_SIZE = 56;
const FOCUS_NODE_SIZE = 30;

function at<T>(values: readonly [T, ...T[]], index: number): T {
  return values[index % values.length] ?? values[0];
}

export function materialTitle(node: GraphNode): string {
  return node.material_title ?? "Unknown material";
}

/**
 * The materials of the graph, those with the most notes first. The colours go round, and every
 * round takes the next shape: a pair repeats only from the 26th material on.
 */
export function listMaterials(nodes: readonly GraphNode[]): GraphMaterial[] {
  const counts = new Map<string, { title: string; notesCount: number }>();
  for (const node of nodes) {
    const notesCount = (counts.get(node.material_id)?.notesCount ?? 0) + 1;
    counts.set(node.material_id, { title: materialTitle(node), notesCount });
  }
  return Array.from(counts, ([materialId, material]) => ({ materialId, ...material }))
    .sort(
      (a, b) =>
        b.notesCount - a.notesCount ||
        a.title.localeCompare(b.title) ||
        a.materialId.localeCompare(b.materialId),
    )
    .map((material, index) => ({
      ...material,
      color: at(SERIES_COLORS, index),
      shape: at(NODE_SHAPES, Math.floor(index / SERIES_COLORS.length)),
    }));
}

/** The diameter of a node: its area grows with the number of the notes linking to it. */
export function nodeSize({ links_count, is_focus }: GraphNode): number {
  const size = Math.min(MAX_NODE_SIZE, MIN_NODE_SIZE * Math.sqrt(1 + links_count));
  return is_focus ? Math.max(FOCUS_NODE_SIZE, size) : size;
}

export function toElements(
  graph: NotesGraph,
  materials: readonly GraphMaterial[],
  positions: ReadonlyMap<string, Point>,
): ElementDefinition[] {
  const byId = new Map(materials.map((material) => [material.materialId, material]));
  const nodes = graph.nodes.map((node): ElementDefinition => {
    const material = byId.get(node.material_id);
    const position = positions.get(node.note_id);
    return {
      group: "nodes",
      ...(position ? { position } : {}),
      data: {
        id: node.note_id,
        materialId: node.material_id,
        // On one line: the canvas wraps the label itself.
        label: node.label.replace(/\s+/g, " "),
        color: material?.color ?? SERIES_COLORS[0],
        shape: material?.shape ?? NODE_SHAPES[0],
        size: nodeSize(node),
        isFocus: node.is_focus,
        isOtherMaterial: node.is_other_material,
      },
    };
  });
  const edges = graph.edges.map(({ source, target }): ElementDefinition => ({
    group: "edges",
    data: { id: `${source}>${target}`, source, target },
  }));
  return [...nodes, ...edges];
}
