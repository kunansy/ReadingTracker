const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

/** Motion counts as allowed where `matchMedia` is missing. */
export function browserPrefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia(REDUCED_MOTION_QUERY).matches;
}
