import { memo } from "react";

import type { GraphMaterial, NodeShape } from "./elements";

/** The shapes of cytoscape in a box of 16 by 16. */
const SHAPE_PATHS: Readonly<Record<NodeShape, string>> = {
  ellipse: "M1 8a7 7 0 1 0 14 0a7 7 0 1 0 -14 0z",
  diamond: "M8 1l7 7l-7 7l-7 -7z",
  rectangle: "M2 2h12v12h-12z",
  triangle: "M8 1l7 14h-14z",
  hexagon: "M4.5 1h7l3.5 7l-3.5 7h-7l-3.5 -7z",
};

function Sample({ className, path }: { className: string; path: string }) {
  return (
    <svg
      className={`note-graph__sample ${className}`}
      viewBox="-1 -1 18 18"
      aria-hidden="true"
      focusable="false"
    >
      <path d={path} />
    </svg>
  );
}

interface NoteGraphLegendProps {
  materials: readonly GraphMaterial[];
  hasFocus: boolean;
  hasOtherMaterials: boolean;
  /** The material whose notes are lit. */
  pickedId: string | null;
  onPick: (materialId: string | null) => void;
}

/** Names the material of every colour and shape; a press lights the notes of a material. */
export const NoteGraphLegend = memo(function NoteGraphLegend({
  materials,
  hasFocus,
  hasOtherMaterials,
  pickedId,
  onPick,
}: NoteGraphLegendProps) {
  return (
    <div className="note-graph__legend">
      <ul className="note-graph__materials" aria-label="Materials of the graph">
        {materials.map(({ materialId, title, notesCount, color, shape }) => {
          const isPicked = materialId === pickedId;
          return (
            <li key={materialId}>
              <button
                type="button"
                className="note-graph__material"
                aria-pressed={isPicked}
                onClick={() => onPick(isPicked ? null : materialId)}
              >
                <Sample className={`note-graph__sample--${color}`} path={SHAPE_PATHS[shape]} />
                <span className="note-graph__material-title">{title}</span>
                <span className="note-graph__count">{notesCount}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {hasFocus ? (
        <p className="note-graph__key">
          <Sample className="note-graph__sample--focus" path={SHAPE_PATHS.ellipse} />
          In a ring: this note
        </p>
      ) : null}
      {hasOtherMaterials ? (
        <p className="note-graph__key">
          <Sample className="note-graph__sample--other" path={SHAPE_PATHS.ellipse} />
          Hollow: a note of another material
        </p>
      ) : null}
    </div>
  );
});
