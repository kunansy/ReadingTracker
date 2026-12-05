export interface Point {
  x: number;
  y: number;
}

export interface Size {
  width: number;
  height: number;
}

const VIEWPORT_MARGIN_PX = 8;

/** Moves a box of the given size so that it stays inside the viewport. */
export function clampToViewport(point: Point, box: Size, viewport: Size): Point {
  const maxX = viewport.width - box.width - VIEWPORT_MARGIN_PX;
  const maxY = viewport.height - box.height - VIEWPORT_MARGIN_PX;
  return {
    x: Math.max(VIEWPORT_MARGIN_PX, Math.min(point.x, maxX)),
    y: Math.max(VIEWPORT_MARGIN_PX, Math.min(point.y, maxY)),
  };
}
