import { describe, expect, test, vi } from "vitest";

import { createMotionStore, MOTION_STORAGE_KEY, type MotionEnvironment } from "./motionPreference";

type Listener = (event: { key: string | null }) => void;

function createFakeEnvironment(initial: Record<string, string> = {}) {
  const items = new Map(Object.entries(initial));
  const storageListeners: Listener[] = [];
  const env = {
    getStorage: () => ({
      getItem: (key: string) => items.get(key) ?? null,
      setItem: (key: string, value: string) => {
        items.set(key, value);
      },
    }),
    storageEvents: {
      addEventListener: (_type: string, listener: Listener) => {
        storageListeners.push(listener);
      },
    },
  } as unknown as MotionEnvironment;

  return {
    env,
    items,
    changeInOtherTab(key: string | null, value?: string) {
      if (key !== null && value !== undefined) {
        items.set(key, value);
      }
      storageListeners.forEach((listener) => listener({ key }));
    },
  };
}

function blockedStorage(): never {
  throw new DOMException("blocked", "SecurityError");
}

describe("motion store", () => {
  test("defaults to calm when nothing is stored", () => {
    expect(createMotionStore(createFakeEnvironment().env).getPreference()).toBe("calm");
  });

  test("reads a stored preference", () => {
    const { env } = createFakeEnvironment({ [MOTION_STORAGE_KEY]: "playful" });

    expect(createMotionStore(env).getPreference()).toBe("playful");
  });

  test("treats an unknown stored value as calm", () => {
    const { env } = createFakeEnvironment({ [MOTION_STORAGE_KEY]: "wild" });

    expect(createMotionStore(env).getPreference()).toBe("calm");
  });

  test("persists a new preference under the motion key and notifies subscribers", () => {
    const { env, items } = createFakeEnvironment();
    const store = createMotionStore(env);
    const notify = vi.fn();
    store.subscribe(notify);

    store.setPreference("playful");

    expect(MOTION_STORAGE_KEY).toBe("motion");
    expect(items.get("motion")).toBe("playful");
    expect(store.getPreference()).toBe("playful");
    expect(notify).toHaveBeenCalledTimes(1);
  });

  test("stops notifying after unsubscribe", () => {
    const store = createMotionStore(createFakeEnvironment().env);
    const notify = vi.fn();
    const unsubscribe = store.subscribe(notify);

    unsubscribe();
    store.setPreference("playful");

    expect(notify).not.toHaveBeenCalled();
  });

  test("falls back to calm when storage cannot be read", () => {
    const store = createMotionStore({
      ...createFakeEnvironment().env,
      getStorage: blockedStorage,
    });

    expect(store.getPreference()).toBe("calm");
  });

  test("keeps the choice in memory when storage cannot be written", () => {
    const store = createMotionStore({
      ...createFakeEnvironment().env,
      getStorage: blockedStorage,
    });

    store.setPreference("playful");

    expect(store.getPreference()).toBe("playful");
  });

  test("picks up a preference saved in another tab", () => {
    const fake = createFakeEnvironment();
    const store = createMotionStore(fake.env);
    const notify = vi.fn();
    store.subscribe(notify);
    expect(store.getPreference()).toBe("calm");

    fake.changeInOtherTab(MOTION_STORAGE_KEY, "playful");

    expect(store.getPreference()).toBe("playful");
    expect(notify).toHaveBeenCalledTimes(1);
  });

  test("returns to calm when another tab clears the storage", () => {
    const fake = createFakeEnvironment({ [MOTION_STORAGE_KEY]: "playful" });
    const store = createMotionStore(fake.env);
    expect(store.getPreference()).toBe("playful");

    fake.items.clear();
    fake.changeInOtherTab(null);

    expect(store.getPreference()).toBe("calm");
  });

  test("ignores another tab's change to an unrelated key", () => {
    const fake = createFakeEnvironment();
    const store = createMotionStore(fake.env);
    const notify = vi.fn();
    store.subscribe(notify);

    fake.changeInOtherTab("theme", "dark");

    expect(notify).not.toHaveBeenCalled();
  });
});
