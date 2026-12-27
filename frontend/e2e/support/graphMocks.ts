import type { GraphEdge, GraphNode, NotesGraph } from "../../src/api/schema";

/** Made-up notes: the pictures of README.md are taken of them. */
const MATERIALS = [
  "Designing Data-Intensive Applications",
  "Чистая архитектура",
  "SICP",
  "Database Internals",
  "Thinking in Systems",
  "The Art of Readable Code",
  "A Philosophy of Software Design",
];

interface MockNote {
  material: number;
  content: string;
  /** The index of the note this one links to. */
  link?: number;
}

const NOTES: readonly MockNote[] = [
  { material: 0, content: "**Replication** keeps a copy of the same data on several machines" },
  { material: 0, content: "The leader takes *every* write and sends it to the followers", link: 0 },
  {
    material: 0,
    content:
      "An asynchronous follower lags behind the leader:\n\n- a reader may miss their own write;\n- two reads may go back in time.\n\nThe lag is $t_{read} - t_{write}$, see `pg_last_xact_replay_timestamp()`",
    link: 1,
  },
  { material: 0, content: "A quorum of $w + r > n$ nodes reads at least one fresh copy", link: 0 },
  { material: 0, content: "Partitioning splits the data so that each node holds a part of it" },
  { material: 0, content: "A hash of the key spreads the load but loses range queries", link: 4 },
  { material: 3, content: "Consistent hashing moves few keys when a node joins", link: 5 },
  { material: 3, content: "A B-tree updates pages in place, an LSM tree only appends" },
  { material: 3, content: "Compaction merges the sorted runs and drops the deleted keys", link: 7 },
  { material: 3, content: "A write-ahead log makes the page updates survive a crash", link: 7 },
  { material: 0, content: "The log of the leader is what the followers apply", link: 9 },
  {
    material: 1,
    content: "Зависимости направлены внутрь: детали знают о правилах, но не наоборот",
  },
  { material: 1, content: "Граница проходит там, где причины изменений различаются", link: 11 },
  { material: 6, content: "A deep module hides much behind a small interface", link: 12 },
  { material: 6, content: "A shallow module costs more to learn than it saves", link: 13 },
  { material: 5, content: "A name should tell what the reader would otherwise look up", link: 14 },
  { material: 1, content: "База данных — деталь: правила не должны знать о ней", link: 11 },
  {
    material: 2,
    content: "An abstraction barrier separates the use of data from its form",
    link: 13,
  },
  { material: 2, content: "A procedure is a pattern for the evolution of a process" },
  { material: 2, content: "Tail recursion runs an iterative process in constant space", link: 18 },
  { material: 4, content: "A stock changes slowly even when its flows change at once" },
  { material: 4, content: "A delay in a feedback loop makes the system oscillate", link: 20 },
  { material: 0, content: "Retries without a backoff turn a delay into an outage", link: 21 },
  { material: 4, content: "The purpose of a system is seen in what it does, not in what it says" },
  { material: 5, content: "Early returns keep the main path at one level of indentation" },
];

const noteUuid = (index: number): string =>
  `7e57da7a-0000-4000-8000-${String(index + 1).padStart(12, "0")}`;
const materialUuid = (index: number): string =>
  `7e57da7a-0000-4000-9000-${String(index + 1).padStart(12, "0")}`;

export const GRAPH_MATERIAL_ID = materialUuid(0);

function plainText(content: string): string {
  return content.replace(/[*`]/g, "");
}

function buildNode({ material, content }: MockNote, index: number): GraphNode {
  return {
    note_id: noteUuid(index),
    material_id: materialUuid(material),
    material_title: MATERIALS[material] ?? null,
    label: `${plainText(content).slice(0, 50)}...`,
    content,
    note_number: index + 1,
    links_count: NOTES.filter(({ link }) => link === index).length,
    is_focus: false,
    is_other_material: false,
  };
}

const NODES = NOTES.map(buildNode);
const EDGES = NOTES.flatMap(({ link }, index): GraphEdge[] =>
  link === undefined ? [] : [{ source: noteUuid(index), target: noteUuid(link) }],
);

function linkedWith(start: ReadonlySet<string>): Set<string> {
  const linked = new Set(start);
  let size: number;
  do {
    size = linked.size;
    for (const { source, target } of EDGES) {
      if (linked.has(source) || linked.has(target)) {
        linked.add(source).add(target);
      }
    }
  } while (linked.size > size);
  return linked;
}

function subgraph(noteIds: ReadonlySet<string>, mark: (node: GraphNode) => GraphNode): NotesGraph {
  return {
    nodes: NODES.filter((node) => noteIds.has(node.note_id)).map(mark),
    edges: EDGES.filter(({ source }) => noteIds.has(source)),
  };
}

function materialGraph(materialId: string): NotesGraph {
  const own = NODES.filter((node) => node.material_id === materialId);
  return subgraph(linkedWith(new Set(own.map((node) => node.note_id))), (node) => ({
    ...node,
    is_other_material: node.material_id !== materialId,
  }));
}

/** The answers of the two graph routes; `undefined` for any other URL. */
export function mockGraph(url: URL): unknown {
  if (url.pathname === "/api/v1/notes/graph") {
    const materialId = url.searchParams.get("material_id");
    return {
      graph: materialId ? materialGraph(materialId) : { nodes: NODES, edges: EDGES },
      titles: Object.fromEntries(MATERIALS.map((title, index) => [materialUuid(index), title])),
      material_id: materialId,
    };
  }
  if (url.pathname === "/api/v1/notes/links-network") {
    const focusId = noteUuid(1);
    return subgraph(linkedWith(new Set([focusId])), (node) => ({
      ...node,
      is_focus: node.note_id === focusId,
    }));
  }
  return undefined;
}
