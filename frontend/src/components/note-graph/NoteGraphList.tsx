import { type KeyboardEvent, memo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import type { GraphNode } from "../../api/schema";
import { materialTitle } from "./elements";

interface NoteGraphListProps {
  nodes: readonly GraphNode[];
  onFocus: (noteId: string) => void;
  onBlur: () => void;
}

function targetIndex(key: string, index: number, count: number): number | undefined {
  switch (key) {
    case "ArrowDown":
    case "ArrowRight":
      return Math.min(index + 1, count - 1);
    case "ArrowUp":
    case "ArrowLeft":
      return Math.max(index - 1, 0);
    case "Home":
      return 0;
    case "End":
      return count - 1;
    default:
      return undefined;
  }
}

function linkName(node: GraphNode): string {
  const marks = node.is_focus ? ", this note" : "";
  return `${node.label} «${materialTitle(node)}», ${node.links_count} linking here${marks}`;
}

/**
 * The notes of the graph as links, for the keyboard and for a screen reader. Tab stops here once,
 * the arrows go through the notes: a graph can hold thousands of them.
 */
export const NoteGraphList = memo(function NoteGraphList({
  nodes,
  onFocus,
  onBlur,
}: NoteGraphListProps) {
  const listRef = useRef<HTMLUListElement>(null);
  const [tabStop, setTabStop] = useState(0);
  // The graph can have lost notes since the last focus.
  const current = Math.min(tabStop, nodes.length - 1);

  const onKeyDown = (event: KeyboardEvent, index: number) => {
    if (event.key === "Escape") {
      onBlur();
      return;
    }
    const next = targetIndex(event.key, index, nodes.length);
    if (next === undefined) {
      return;
    }
    event.preventDefault();
    listRef.current?.querySelectorAll("a")[next]?.focus();
  };

  return (
    <ul ref={listRef} className="visually-hidden" aria-label="Notes of the graph">
      {nodes.map((node, index) => (
        <li key={node.note_id}>
          <Link
            to={`/notes/${node.note_id}`}
            tabIndex={index === current ? 0 : -1}
            onFocus={() => {
              setTabStop(index);
              onFocus(node.note_id);
            }}
            onBlur={onBlur}
            onKeyDown={(event) => onKeyDown(event, index)}
          >
            {linkName(node)}
          </Link>
        </li>
      ))}
    </ul>
  );
});
