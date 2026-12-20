const ASPECT = 0.5;
const MIN_HEIGHT = 220;
const MAX_HEIGHT = 460;

/** The height of a chart with axes: half its width, within the limits a phone and a 4K screen set. */
export function chartHeight(width: number): number {
  return Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, width * ASPECT));
}
