import cytoscape, { type Collection, type Core, type EventObjectNode } from "cytoscape";

import type { NotesGraph } from "../../api/schema";
import { browserPrefersReducedMotion } from "../../motion/reducedMotion";
import { type GraphMaterial, type Point, toElements } from "./elements";
import { ACTIVE, buildStyle, DIMMED, NEAR, readPalette } from "./graphStyle";
import { layOut } from "./layout";

const FIT_PADDING_PX = 40;
/** A graph of two notes is not blown up to fill the frame. */
const MAX_FIT_ZOOM = 1.25;
const MAX_ZOOM = 4;
const MIN_ZOOM_OF_FIT = 0.5;
const ZOOM_STEP = 1.4;
const MOVE_MS = 200;
const SWIPE_TOLERANCE_PX = 8;
const ROOT_FONT_PX = 16;

export interface NotePlace extends Point {
  /** From the centre of the node to its edge. */
  radius: number;
  isInLowerHalf: boolean;
}

export interface GraphViewOptions {
  container: HTMLElement;
  graph: NotesGraph;
  materials: readonly GraphMaterial[];
  onOpen: (noteId: string) => void;
  /** The mouse is over the note; `null`: it has left. */
  onHover: (noteId: string | null) => void;
  /** A finger has touched the note, or the space between the notes: `null`. */
  onTouch: (noteId: string | null) => void;
  /** Where the active note is in the frame now. */
  onPlace: (place: NotePlace) => void;
}

export interface GraphView {
  restyle: () => void;
  fit: () => void;
  zoomIn: () => void;
  zoomOut: () => void;
  /** Lights the note and its neighbours; `isCentred` also brings it into the frame. */
  setActive: (noteId: string | null, isCentred?: boolean) => void;
  /** Lights the notes of the material while no note is active. */
  setMaterial: (materialId: string | null) => void;
  destroy: () => void;
}

/**
 * One finger scrolls the page past the graph: cytoscape would take its moves for a pan. Two
 * fingers move and zoom the graph. Returns whether the last touch was a scroll and not a tap.
 */
function leaveSwipesToThePage(container: HTMLElement, signal: AbortSignal): () => boolean {
  let start: Point = { x: 0, y: 0 };
  let isSwipe = false;

  container.addEventListener(
    "touchstart",
    ({ touches }) => {
      const [touch] = touches;
      if (touch && touches.length === 1) {
        start = { x: touch.clientX, y: touch.clientY };
        isSwipe = false;
      }
    },
    { capture: true, passive: true, signal },
  );
  container.addEventListener(
    "touchmove",
    (event) => {
      const [touch] = event.touches;
      if (!touch || event.touches.length > 1) {
        return;
      }
      event.stopPropagation();
      const distance = Math.hypot(touch.clientX - start.x, touch.clientY - start.y);
      isSwipe ||= distance > SWIPE_TOLERANCE_PX;
    },
    { capture: true, passive: true, signal },
  );
  return () => isSwipe;
}

function isTouch({ originalEvent }: EventObjectNode): boolean {
  return originalEvent.type.startsWith("touch");
}

function drawGraph(options: GraphViewOptions, positions: ReadonlyMap<string, Point>): GraphView {
  const { container, graph, materials } = options;
  const listeners = new AbortController();
  const wasSwipe = leaveSwipesToThePage(container, listeners.signal);
  const unit = parseFloat(getComputedStyle(document.documentElement).fontSize) / ROOT_FONT_PX || 1;

  const cy: Core = cytoscape({
    container,
    elements: toElements(graph, materials, positions),
    style: buildStyle(readPalette(container), unit),
    layout: { name: "preset", fit: false },
    maxZoom: MAX_ZOOM * unit,
    boxSelectionEnabled: false,
    autounselectify: true,
  });

  let activeId: string | null = null;
  let materialId: string | null = null;
  // Until the reader moves the graph it follows the size of the frame.
  let isFitted = true;

  const placeActive = () => {
    if (activeId === null) {
      return;
    }
    const node = cy.getElementById(activeId);
    const { x, y } = node.renderedPosition();
    const radius = node.renderedOuterWidth() / 2;
    options.onPlace({ x, y, radius, isInLowerHalf: y > cy.height() / 2 });
  };

  const light = (lit: Collection | null) => {
    cy.batch(() => {
      cy.elements().removeClass([DIMMED, NEAR, ACTIVE]);
      if (lit) {
        cy.elements().difference(lit).addClass(DIMMED);
      }
    });
  };

  const relight = () => {
    if (activeId !== null) {
      const node = cy.getElementById(activeId);
      const near = node.closedNeighborhood();
      light(near);
      near.addClass(NEAR);
      node.addClass(ACTIVE);
      return;
    }
    light(
      materialId === null
        ? null
        : cy.nodes().filter((node) => node.data("materialId") === materialId),
    );
  };

  const move = (target: { zoom?: number; pan?: Point }) => {
    cy.stop();
    if (browserPrefersReducedMotion()) {
      cy.viewport({ zoom: target.zoom ?? cy.zoom(), pan: target.pan ?? cy.pan() });
      return;
    }
    cy.animate(target, { duration: MOVE_MS });
  };

  const frame = () => ({ width: cy.width(), height: cy.height() });

  /** Moves the lower limit of the zoom too: it would hold the graph too large for a small frame. */
  const fitView = () => {
    const { width, height } = frame();
    const box = cy.elements().boundingBox();
    const room = Math.min(
      (width - 2 * FIT_PADDING_PX) / box.w,
      (height - 2 * FIT_PADDING_PX) / box.h,
    );
    const zoom = Math.min(Math.max(room, Number.EPSILON), MAX_FIT_ZOOM * unit);
    const pan = {
      x: width / 2 - (zoom * (box.x1 + box.x2)) / 2,
      y: height / 2 - (zoom * (box.y1 + box.y2)) / 2,
    };
    cy.minZoom(zoom * MIN_ZOOM_OF_FIT);
    return { zoom, pan };
  };

  const zoomBy = (factor: number) => {
    const { width, height } = frame();
    const zoom = Math.min(cy.maxZoom(), Math.max(cy.minZoom(), cy.zoom() * factor));
    const ratio = zoom / cy.zoom();
    const { x, y } = cy.pan();
    isFitted = false;
    move({
      zoom,
      pan: { x: width / 2 - (width / 2 - x) * ratio, y: height / 2 - (height / 2 - y) * ratio },
    });
  };

  cy.viewport(fitView());

  let hoveredId: string | null = null;
  const hover = (noteId: string | null) => {
    if (noteId !== hoveredId) {
      hoveredId = noteId;
      options.onHover(noteId);
    }
  };
  // The mouse may leave the frame straight from a note and come back to it: cytoscape reports the
  // first only as a mouseout of the graph and the second only as a mousemove.
  cy.on("mouseover mousemove", "node", ({ target }: EventObjectNode) => hover(target.id()));
  cy.on("mouseout", () => hover(null));
  cy.on("tap", (event: EventObjectNode) => {
    const noteId =
      event.target === (cy as unknown) || !event.target.isNode() ? null : event.target.id();
    if (!isTouch(event)) {
      if (noteId !== null) {
        options.onOpen(noteId);
      }
      return;
    }
    if (!wasSwipe()) {
      options.onTouch(noteId);
    }
  });
  cy.on("viewport position", placeActive);
  cy.on("dragpan pinchzoom scrollzoom", () => {
    isFitted = false;
  });
  cy.on("resize", () => {
    if (isFitted) {
      cy.viewport(fitView());
    }
  });

  return {
    restyle: () => {
      cy.style(buildStyle(readPalette(container), unit));
    },
    fit: () => {
      isFitted = true;
      move(fitView());
    },
    zoomIn: () => zoomBy(ZOOM_STEP),
    zoomOut: () => zoomBy(1 / ZOOM_STEP),
    setActive: (noteId, isCentred = false) => {
      activeId = noteId;
      relight();
      placeActive();
      if (noteId !== null && isCentred) {
        const { x, y } = cy.getElementById(noteId).position();
        const { width, height } = frame();
        isFitted = false;
        move({ pan: { x: width / 2 - x * cy.zoom(), y: height / 2 - y * cy.zoom() } });
      }
    },
    setMaterial: (next) => {
      materialId = next;
      relight();
    },
    destroy: () => {
      listeners.abort();
      cy.destroy();
    },
  };
}

/** Lays the notes out, then draws them. Returns a function that undoes both. */
export function startGraph(
  options: GraphViewOptions,
  onDrawn: (view: GraphView) => void,
): () => void {
  const { clientWidth, clientHeight } = options.container;
  let view: GraphView | undefined;
  // Drawn only now: cytoscape would repaint the whole graph between the steps of the layout.
  const cancelLayout = layOut(options.graph, clientWidth / clientHeight || 1, (positions) => {
    view = drawGraph(options, positions);
    onDrawn(view);
  });
  return () => {
    cancelLayout();
    view?.destroy();
  };
}
