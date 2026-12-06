import { statePath } from "../utils/statePath";

const DEFAULT_PATH = "/";
const LOGIN_PATH = "/login";
// Pages that change the stored data: never the first thing shown after a login.
const PATHS_ACTING_ON_OPEN = ["/system/backup", "/system/restore"];

export type LoginLocationState = { from?: unknown } | null;

/** The in-app path to open after login; anything unsafe or unknown becomes the home page. */
export function returnPath(state: unknown): string {
  const from = statePath(state, DEFAULT_PATH);

  // The router matches paths without regard to case.
  const pathname = (from.split(/[?#]/, 1)[0] ?? "").replace(/\/+$/, "").toLowerCase();
  if (pathname === LOGIN_PATH || PATHS_ACTING_ON_OPEN.includes(pathname)) {
    return DEFAULT_PATH;
  }
  return from;
}
