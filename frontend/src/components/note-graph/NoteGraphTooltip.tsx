import type { CSSProperties } from "react";
import { Link } from "react-router-dom";

import type { GraphNode } from "../../api/schema";
import { NoteContent } from "../NoteContent";
import { materialTitle } from "./elements";
import type { NotePlace } from "./graphView";

interface NoteGraphTooltipProps {
  node: GraphNode;
  place: NotePlace;
  /** A finger cannot hover: the tooltip stays, scrolls and offers the note. */
  isPinned: boolean;
}

/** The text of the active note, next to its node. */
export function NoteGraphTooltip({ node, place, isPinned }: NoteGraphTooltipProps) {
  const side = place.isInLowerHalf ? "above" : "below";
  const kind = isPinned ? " note-graph__tooltip--pinned" : "";
  const style = {
    "--node-x": `${place.x}px`,
    "--node-y": `${place.y}px`,
    "--node-radius": `${place.radius}px`,
  } as CSSProperties;

  return (
    <div
      className={`note-graph__tooltip note-graph__tooltip--${side}${kind}`}
      style={style}
      // The links of the hidden list say the same.
      aria-hidden={isPinned ? undefined : true}
      inert={!isPinned}
    >
      <p className="note-graph__eyebrow">
        {materialTitle(node)} · Note {node.note_number}
      </p>
      <NoteContent className="note-graph__content" content={node.content} isPreview />
      {isPinned ? (
        <Link className="note-graph__open" to={`/notes/${node.note_id}`}>
          Open the note
        </Link>
      ) : null}
    </div>
  );
}
