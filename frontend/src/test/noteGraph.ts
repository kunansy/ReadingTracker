import type cytoscape from "cytoscape";
import type { Core } from "cytoscape";

import type { GraphNode } from "../api/schema";

type CytoscapeModule = { default: (options: cytoscape.CytoscapeOptions) => Core };

/** The instances drawn since the last reset, the last one at the end. */
export const drawn: Core[] = [];

/** For `vi.mock("cytoscape")`: the real library without the canvas, which jsdom does not have. */
export async function withoutCanvas(
  importOriginal: () => Promise<CytoscapeModule>,
): Promise<CytoscapeModule> {
  const { default: original } = await importOriginal();
  return {
    default: (options) => {
      const cy = original({ ...options, headless: true, styleEnabled: true });
      drawn.push(cy);
      return cy;
    },
  };
}

export function graphNode(fields: Partial<GraphNode> & Pick<GraphNode, "note_id">): GraphNode {
  return {
    material_id: "material",
    material_title: "SICP",
    label: `note ${fields.note_id}...`,
    content: `note ${fields.note_id}`,
    note_number: 1,
    links_count: 0,
    is_focus: false,
    is_other_material: false,
    ...fields,
  };
}
