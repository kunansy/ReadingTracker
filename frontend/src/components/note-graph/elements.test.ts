import { describe, expect, it } from "vitest";

import { graphNode } from "../../test/noteGraph";
import { listMaterials, nodeSize, toElements } from "./elements";

describe("listMaterials", () => {
  it("puts the materials with the most notes first, then goes by the title", () => {
    const materials = listMaterials([
      graphNode({ note_id: "1", material_id: "b", material_title: "B" }),
      graphNode({ note_id: "2", material_id: "c", material_title: "C" }),
      graphNode({ note_id: "3", material_id: "c", material_title: "C" }),
      graphNode({ note_id: "4", material_id: "a", material_title: "A" }),
    ]);

    expect(materials).toEqual([
      { materialId: "c", title: "C", notesCount: 2, color: 1, shape: "ellipse" },
      { materialId: "a", title: "A", notesCount: 1, color: 2, shape: "ellipse" },
      { materialId: "b", title: "B", notesCount: 1, color: 3, shape: "ellipse" },
    ]);
  });

  it("gives every one of 25 materials its own pair of a colour and a shape", () => {
    const nodes = Array.from({ length: 26 }, (_, index) =>
      graphNode({
        note_id: String(index),
        material_id: `m${String(index).padStart(2, "0")}`,
        material_title: `m${String(index).padStart(2, "0")}`,
      }),
    );

    const marks = listMaterials(nodes).map(({ color, shape }) => `${color} ${shape}`);

    expect(marks[4]).toBe("5 ellipse");
    expect(marks[5]).toBe("1 diamond");
    expect(new Set(marks.slice(0, 25)).size).toBe(25);
    expect(marks[25]).toBe(marks[0]);
  });

  it("names a material whose title is not known", () => {
    const [material] = listMaterials([graphNode({ note_id: "1", material_title: null })]);

    expect(material?.title).toBe("Unknown material");
  });
});

describe("nodeSize", () => {
  it("grows with the notes linking to the note, up to a limit", () => {
    const size = (links_count: number) => nodeSize(graphNode({ note_id: "1", links_count }));

    expect(size(0)).toBe(16);
    expect(size(3)).toBe(32);
    expect(size(1000)).toBe(56);
  });

  it("keeps the focus visible without any links to it", () => {
    expect(nodeSize(graphNode({ note_id: "1", is_focus: true }))).toBe(30);
  });
});

describe("toElements", () => {
  const nodes = [
    graphNode({ note_id: "1", label: "two\n\nlines...", is_focus: true }),
    graphNode({ note_id: "2", material_id: "other", is_other_material: true, links_count: 3 }),
  ];
  const graph = { nodes, edges: [{ source: "1", target: "2" }] };

  it("turns the notes into nodes and the links into directed edges", () => {
    const positions = new Map([["1", { x: 5, y: 6 }]]);

    expect(toElements(graph, listMaterials(nodes), positions)).toEqual([
      {
        group: "nodes",
        position: { x: 5, y: 6 },
        data: {
          id: "1",
          materialId: "material",
          label: "two lines...",
          color: 1,
          shape: "ellipse",
          size: 30,
          isFocus: true,
          isOtherMaterial: false,
        },
      },
      {
        group: "nodes",
        position: undefined,
        data: {
          id: "2",
          materialId: "other",
          label: "note 2...",
          color: 2,
          shape: "ellipse",
          size: 32,
          isFocus: false,
          isOtherMaterial: true,
        },
      },
      { group: "edges", data: { id: "1>2", source: "1", target: "2" } },
    ]);
  });

  it("is empty for an empty graph", () => {
    expect(toElements({ nodes: [], edges: [] }, [], new Map())).toEqual([]);
  });
});
