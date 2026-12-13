import { useSyncExternalStore } from "react";

export const THEME_STORAGE_KEY = "theme";
export const THEME_PREFERENCES = ["system", "light", "dark"] as const;

export type ThemePreference = (typeof THEME_PREFERENCES)[number];
export type ResolvedTheme = Exclude<ThemePreference, "system">;

type SchemeQuery = Pick<MediaQueryList, "matches" | "addEventListener">;

export interface ThemeEnvironment {
  /** A thunk: merely reading `localStorage` throws when the browser blocks storage. */
  getStorage: () => Pick<Storage, "getItem" | "setItem">;
  /** `null` where `matchMedia` is missing; the system theme then counts as light. */
  darkScheme: SchemeQuery | null;
  storageEvents: Pick<Window, "addEventListener">;
}

export interface ThemeStore {
  getPreference: () => ThemePreference;
  getResolved: () => ResolvedTheme;
  setPreference: (next: ThemePreference) => void;
  subscribe: (notify: () => void) => () => void;
}

function isThemePreference(value: unknown): value is ThemePreference {
  return THEME_PREFERENCES.some((preference) => preference === value);
}

export function createThemeStore(env: ThemeEnvironment): ThemeStore {
  const listeners = new Set<() => void>();
  let preference: ThemePreference | null = null;

  function readStored(): ThemePreference {
    try {
      const stored = env.getStorage().getItem(THEME_STORAGE_KEY);
      return isThemePreference(stored) ? stored : "system";
    } catch {
      return "system";
    }
  }

  function getPreference(): ThemePreference {
    preference ??= readStored();
    return preference;
  }

  function notifyAll(): void {
    listeners.forEach((notify) => notify());
  }

  env.storageEvents.addEventListener("storage", (event) => {
    // A null key means the whole storage was cleared.
    if (event.key === THEME_STORAGE_KEY || event.key === null) {
      preference = readStored();
      notifyAll();
    }
  });
  env.darkScheme?.addEventListener("change", notifyAll);

  return {
    getPreference,
    getResolved() {
      const current = getPreference();
      if (current !== "system") {
        return current;
      }
      return env.darkScheme?.matches ? "dark" : "light";
    },
    setPreference(next) {
      preference = next;
      try {
        env.getStorage().setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Storage may be unavailable (private mode): the choice then lasts until the page reloads.
      }
      notifyAll();
    },
    subscribe(notify) {
      listeners.add(notify);
      return () => {
        listeners.delete(notify);
      };
    },
  };
}

let browserStore: ThemeStore | null = null;

function getBrowserStore(): ThemeStore {
  browserStore ??= createThemeStore({
    getStorage: () => window.localStorage,
    darkScheme:
      typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-color-scheme: dark)")
        : null,
    storageEvents: window,
  });
  return browserStore;
}

export function useThemePreference(): [ThemePreference, (next: ThemePreference) => void] {
  const store = getBrowserStore();
  return [useSyncExternalStore(store.subscribe, store.getPreference), store.setPreference];
}

/** The theme actually on screen: the system setting stands in for the "system" preference. */
export function useResolvedTheme(): ResolvedTheme {
  const store = getBrowserStore();
  return useSyncExternalStore(store.subscribe, store.getResolved);
}
