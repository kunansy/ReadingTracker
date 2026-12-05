const DEFAULT_PATH = "/";
const LOGIN_PATH = "/login";
// These pages start their operation as soon as they are shown.
const PATHS_ACTING_ON_OPEN = ["/system/backup", "/system/restore"];

export type LoginLocationState = { from?: unknown } | null;

/** The in-app path to open after login; anything unsafe or unknown becomes the home page. */
export function returnPath(state: unknown): string {
  const from =
    state !== null && typeof state === "object" && "from" in state ? state.from : undefined;
  if (typeof from !== "string" || !from.startsWith("/") || from.startsWith("//")) {
    return DEFAULT_PATH;
  }

  // The router matches paths without regard to case.
  const pathname = from.split(/[?#]/, 1)[0].replace(/\/+$/, "").toLowerCase();
  if (pathname === LOGIN_PATH || PATHS_ACTING_ON_OPEN.includes(pathname)) {
    return DEFAULT_PATH;
  }
  return from;
}
