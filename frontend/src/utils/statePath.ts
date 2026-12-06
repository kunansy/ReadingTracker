/** The in-app path a page was opened from, as passed in the router state, or `fallback`. */
export function statePath(state: unknown, fallback: string): string {
  const from =
    state !== null && typeof state === "object" && "from" in state ? state.from : undefined;
  if (typeof from !== "string" || !from.startsWith("/") || from.startsWith("//")) {
    return fallback;
  }
  return from;
}
