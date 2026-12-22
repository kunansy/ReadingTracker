import type { CSSProperties } from "react";

/** The position of an item in its list, read by `.motion-rise-in` to delay the entrance. */
export function staggerStyle(index: number): CSSProperties {
  return { "--index": index } as CSSProperties;
}
