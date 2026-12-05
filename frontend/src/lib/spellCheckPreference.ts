import { useSyncExternalStore } from "react";

const STORAGE_KEY = "spell-check-enabled";
const DISABLED = "false";

const listeners = new Set<() => void>();
let isEnabled: boolean | null = null;

function readEnabled(): boolean {
  if (isEnabled === null) {
    try {
      isEnabled = localStorage.getItem(STORAGE_KEY) !== DISABLED;
    } catch {
      isEnabled = true;
    }
  }
  return isEnabled;
}

function writeEnabled(next: boolean): void {
  isEnabled = next;
  try {
    localStorage.setItem(STORAGE_KEY, String(next));
  } catch {
    // Storage may be unavailable (private mode): the choice then lasts until the page reloads.
  }
  listeners.forEach((notify) => notify());
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

/** Whether note text may be sent to the external spell checker; shared by every editor on the page. */
export function useSpellCheckEnabled(): [boolean, (next: boolean) => void] {
  return [useSyncExternalStore(subscribe, readEnabled), writeEnabled];
}
