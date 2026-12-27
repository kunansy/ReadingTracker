import { queryOptions, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { errorMessage } from "../../api/client";
import type { NotesGraph } from "../../api/schema";
import { useResolvedTheme } from "../../theme/themePreference";
import { listMaterials } from "./elements";
import type { GraphView, NotePlace } from "./graphView";
import { NoteGraphLegend } from "./NoteGraphLegend";
import { NoteGraphList } from "./NoteGraphList";
import { NoteGraphTooltip } from "./NoteGraphTooltip";

import "../../styles/notes/note_graph.css";

// cytoscape is loaded only by the pages that draw a graph; the browser keeps a loaded module.
const viewModule = queryOptions({
  queryKey: ["note-renderer", "graph"],
  queryFn: async () => (await import("./graphView")).startGraph,
  staleTime: Infinity,
  gcTime: Infinity,
  networkMode: "always",
});

interface ActiveNote {
  noteId: string;
  isPinned: boolean;
  /** Reached with the keyboard: the note may be out of the frame. */
  isCentred: boolean;
}

interface NoteGraphProps {
  /** The same object until the data changes: a new one is laid out again. */
  graph: NotesGraph;
  title: string;
}

/**
 * The notes and their links. A mouse shows a note on hover and opens it on a click. A finger
 * shows it with the first tap and opens it with the second one or with the link of the tooltip.
 */
export function NoteGraph({ graph, title }: NoteGraphProps) {
  const navigate = useNavigate();
  const theme = useResolvedTheme();
  const viewQ = useQuery(viewModule);
  const startGraph = viewQ.data;

  const canvasRef = useRef<HTMLDivElement>(null);
  const pinnedRef = useRef<string | null>(null);
  /** `null` until the graph is laid out and drawn. */
  const [view, setView] = useState<GraphView | null>(null);
  const [active, setActive] = useState<ActiveNote | null>(null);
  const [place, setPlace] = useState<NotePlace | null>(null);
  const [pickedId, setPickedId] = useState<string | null>(null);

  const materials = useMemo(() => listMaterials(graph.nodes), [graph]);
  const nodes = useMemo(() => new Map(graph.nodes.map((node) => [node.note_id, node])), [graph]);
  const isDrawn = view !== null;
  const activeNode = active === null ? undefined : nodes.get(active.noteId);

  const activate = useCallback((next: ActiveNote | null) => {
    pinnedRef.current = next?.isPinned ? next.noteId : null;
    setActive(next);
  }, []);

  useEffect(() => {
    const container = canvasRef.current;
    if (!container || !startGraph) {
      return;
    }
    const open = (noteId: string) => {
      navigate(`/notes/${noteId}`);
    };
    const show = (noteId: string | null, isPinned: boolean) =>
      activate(noteId === null ? null : { noteId, isPinned, isCentred: false });
    const stop = startGraph(
      {
        container,
        graph,
        materials,
        onOpen: open,
        onHover: (noteId) => show(noteId, false),
        onTouch: (noteId) => {
          if (noteId !== null && noteId === pinnedRef.current) {
            open(noteId);
          } else {
            show(noteId, true);
          }
        },
        onPlace: setPlace,
      },
      setView,
    );
    return () => {
      stop();
      setView(null);
      activate(null);
      setPickedId(null);
    };
  }, [startGraph, graph, materials, navigate, activate]);

  useEffect(() => view?.restyle(), [view, theme]);
  useEffect(() => view?.setMaterial(pickedId), [view, pickedId]);
  useEffect(() => view?.setActive(active?.noteId ?? null, active?.isCentred), [view, active]);

  const showFocused = useCallback(
    (noteId: string) => activate({ noteId, isPinned: false, isCentred: true }),
    [activate],
  );
  const hide = useCallback(() => activate(null), [activate]);

  if (graph.nodes.length === 0) {
    return <p className="note-graph__empty">No notes to show.</p>;
  }
  if (viewQ.isError) {
    return (
      <div className="note-graph__failure">
        <p className="error" role="alert">
          Failed to load the graph: {errorMessage(viewQ.error)}
        </p>
        <button type="button" className="hint-button" onClick={() => void viewQ.refetch()}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="note-graph" role="group" aria-label={title}>
      <div className="note-graph__frame">
        <div
          ref={canvasRef}
          className="note-graph__canvas"
          data-drawn={isDrawn}
          data-over-note={active !== null && !active.isPinned}
          // Drawn for the eye: the hidden list holds the same notes.
          aria-hidden="true"
        />
        {isDrawn ? null : (
          <p className="note-graph__status" role="status">
            Drawing the graph…
          </p>
        )}
        <div className="note-graph__controls">
          <button
            type="button"
            className="note-graph__control"
            aria-label="Zoom in"
            onClick={() => view?.zoomIn()}
          >
            +
          </button>
          <button
            type="button"
            className="note-graph__control"
            aria-label="Zoom out"
            onClick={() => view?.zoomOut()}
          >
            −
          </button>
          <button
            type="button"
            className="note-graph__control"
            aria-label="Fit the graph"
            onClick={() => view?.fit()}
          >
            <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
              <path d="M1 5V1h4M11 1h4v4M15 11v4h-4M5 15H1v-4" />
            </svg>
          </button>
        </div>
        {active && activeNode && place ? (
          <NoteGraphTooltip node={activeNode} place={place} isPinned={active.isPinned} />
        ) : null}
        <NoteGraphList nodes={graph.nodes} onFocus={showFocused} onBlur={hide} />
      </div>
      <p className="note-graph__hint">
        Tap a note to read it, tap it again to open it. Move the graph with two fingers.
      </p>
      <NoteGraphLegend
        materials={materials}
        hasFocus={graph.nodes.some((node) => node.is_focus)}
        hasOtherMaterials={graph.nodes.some((node) => node.is_other_material)}
        pickedId={pickedId}
        onPick={setPickedId}
      />
    </div>
  );
}
