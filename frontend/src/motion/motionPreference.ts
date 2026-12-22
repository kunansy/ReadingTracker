import { useSyncExternalStore } from "react";

export const MOTION_STORAGE_KEY = "motion";
export const MOTION_PREFERENCES = ["calm", "playful"] as const;
export const DEFAULT_MOTION_PREFERENCE = "calm";

export type MotionPreference = (typeof MOTION_PREFERENCES)[number];

export interface MotionEnvironment {
  /** A thunk: merely reading `localStorage` throws when the browser blocks storage. */
  getStorage: () => Pick<Storage, "getItem" | "setItem">;
  storageEvents: Pick<Window, "addEventListener">;
}

export interface MotionStore {
  getPreference: () => MotionPreference;
  setPreference: (next: MotionPreference) => void;
  subscribe: (notify: () => void) => () => void;
}

function isMotionPreference(value: unknown): value is MotionPreference {
  return MOTION_PREFERENCES.some((preference) => preference === value);
}

export function createMotionStore(env: MotionEnvironment): MotionStore {
  const listeners = new Set<() => void>();
  let preference: MotionPreference | null = null;

  function readStored(): MotionPreference {
    try {
      const stored = env.getStorage().getItem(MOTION_STORAGE_KEY);
      return isMotionPreference(stored) ? stored : DEFAULT_MOTION_PREFERENCE;
    } catch {
      return DEFAULT_MOTION_PREFERENCE;
    }
  }

  function notifyAll(): void {
    listeners.forEach((notify) => notify());
  }

  env.storageEvents.addEventListener("storage", (event) => {
    // A null key means the whole storage was cleared.
    if (event.key === MOTION_STORAGE_KEY || event.key === null) {
      preference = readStored();
      notifyAll();
    }
  });

  return {
    getPreference() {
      preference ??= readStored();
      return preference;
    },
    setPreference(next) {
      preference = next;
      try {
        env.getStorage().setItem(MOTION_STORAGE_KEY, next);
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

let browserStore: MotionStore | null = null;

function getBrowserStore(): MotionStore {
  browserStore ??= createMotionStore({
    getStorage: () => window.localStorage,
    storageEvents: window,
  });
  return browserStore;
}

export function useMotionPreference(): [MotionPreference, (next: MotionPreference) => void] {
  const store = getBrowserStore();
  return [useSyncExternalStore(store.subscribe, store.getPreference), store.setPreference];
}

/** For code outside React, such as a mutation callback. */
export function getMotionPreference(): MotionPreference {
  return getBrowserStore().getPreference();
}
