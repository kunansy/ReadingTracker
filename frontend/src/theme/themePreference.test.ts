import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

import { describe, expect, test, vi } from "vitest";

import { HEADER_COLORS } from "./applyTheme";
import { createThemeStore, THEME_STORAGE_KEY, type ThemeEnvironment } from "./themePreference";

type Listener = (event: { key: string | null }) => void;

function createFakeEnvironment(initial: Record<string, string> = {}, isSystemDark = false) {
  const items = new Map(Object.entries(initial));
  const storageListeners: Listener[] = [];
  const schemeListeners: (() => void)[] = [];
  const darkScheme = {
    matches: isSystemDark,
    addEventListener: (_type: string, listener: () => void) => {
      schemeListeners.push(listener);
    },
  };
  const env = {
    getStorage: () => ({
      getItem: (key: string) => items.get(key) ?? null,
      setItem: (key: string, value: string) => {
        items.set(key, value);
      },
    }),
    darkScheme,
    storageEvents: {
      addEventListener: (_type: string, listener: Listener) => {
        storageListeners.push(listener);
      },
    },
  } as unknown as ThemeEnvironment;

  return {
    env,
    items,
    changeInOtherTab(key: string | null, value?: string) {
      if (key !== null && value !== undefined) {
        items.set(key, value);
      }
      storageListeners.forEach((listener) => listener({ key }));
    },
    setSystemDark(next: boolean) {
      darkScheme.matches = next;
      schemeListeners.forEach((listener) => listener());
    },
  };
}

describe("theme store", () => {
  test("defaults to the system preference when nothing is stored", () => {
    const store = createThemeStore(createFakeEnvironment().env);

    expect(store.getPreference()).toBe("system");
  });

  test("reads a stored preference", () => {
    const { env } = createFakeEnvironment({ [THEME_STORAGE_KEY]: "dark" });

    expect(createThemeStore(env).getPreference()).toBe("dark");
  });

  test("treats an unknown stored value as the system preference", () => {
    const { env } = createFakeEnvironment({ [THEME_STORAGE_KEY]: "sepia" });

    expect(createThemeStore(env).getPreference()).toBe("system");
  });

  test("persists a new preference and notifies subscribers", () => {
    const { env, items } = createFakeEnvironment();
    const store = createThemeStore(env);
    const notify = vi.fn();
    store.subscribe(notify);

    store.setPreference("dark");

    expect(items.get(THEME_STORAGE_KEY)).toBe("dark");
    expect(store.getPreference()).toBe("dark");
    expect(notify).toHaveBeenCalledTimes(1);
  });

  test("stops notifying after unsubscribe", () => {
    const store = createThemeStore(createFakeEnvironment().env);
    const notify = vi.fn();
    const unsubscribe = store.subscribe(notify);

    unsubscribe();
    store.setPreference("light");

    expect(notify).not.toHaveBeenCalled();
  });

  test("falls back to the system preference when storage cannot be read", () => {
    const { env } = createFakeEnvironment();
    const store = createThemeStore({
      ...env,
      getStorage: () => {
        throw new DOMException("blocked", "SecurityError");
      },
    });

    expect(store.getPreference()).toBe("system");
  });

  test("keeps the choice in memory when storage cannot be written", () => {
    const { env } = createFakeEnvironment();
    const store = createThemeStore({
      ...env,
      getStorage: () => {
        throw new DOMException("blocked", "SecurityError");
      },
    });

    store.setPreference("dark");

    expect(store.getPreference()).toBe("dark");
  });

  test("resolves the system preference from the device colour scheme", () => {
    expect(createThemeStore(createFakeEnvironment({}, true).env).getResolved()).toBe("dark");
    expect(createThemeStore(createFakeEnvironment({}, false).env).getResolved()).toBe("light");
  });

  test("an explicit preference wins over the device colour scheme", () => {
    const { env } = createFakeEnvironment({ [THEME_STORAGE_KEY]: "light" }, true);

    expect(createThemeStore(env).getResolved()).toBe("light");
  });

  test("resolves to light where matchMedia is missing", () => {
    const { env } = createFakeEnvironment();

    expect(createThemeStore({ ...env, darkScheme: null }).getResolved()).toBe("light");
  });

  test("follows a device colour scheme change", () => {
    const fake = createFakeEnvironment();
    const store = createThemeStore(fake.env);
    const notify = vi.fn();
    store.subscribe(notify);

    fake.setSystemDark(true);

    expect(store.getResolved()).toBe("dark");
    expect(notify).toHaveBeenCalledTimes(1);
  });

  test("picks up a preference saved in another tab", () => {
    const fake = createFakeEnvironment();
    const store = createThemeStore(fake.env);
    const notify = vi.fn();
    store.subscribe(notify);
    expect(store.getPreference()).toBe("system");

    fake.changeInOtherTab(THEME_STORAGE_KEY, "dark");

    expect(store.getPreference()).toBe("dark");
    expect(notify).toHaveBeenCalledTimes(1);
  });

  test("returns to the system preference when another tab clears the storage", () => {
    const fake = createFakeEnvironment({ [THEME_STORAGE_KEY]: "dark" });
    const store = createThemeStore(fake.env);
    expect(store.getPreference()).toBe("dark");

    fake.items.clear();
    fake.changeInOtherTab(null);

    expect(store.getPreference()).toBe("system");
  });

  test("ignores another tab's change to an unrelated key", () => {
    const fake = createFakeEnvironment();
    const store = createThemeStore(fake.env);
    const notify = vi.fn();
    store.subscribe(notify);

    fake.changeInOtherTab("spell-check-enabled", "false");

    expect(notify).not.toHaveBeenCalled();
  });
});

describe("theme-init.js", () => {
  const script = readFileSync("public/theme-init.js", "utf8");

  function runWith(getItem: () => string | null) {
    const setAttribute = vi.fn();
    const metas = [{ setAttribute: vi.fn() }, { setAttribute: vi.fn() }];
    runInNewContext(script, {
      localStorage: { getItem },
      document: { documentElement: { setAttribute }, querySelectorAll: () => metas },
    });
    return { setAttribute, metaColors: metas.map((meta) => meta.setAttribute.mock.calls) };
  }

  test("reads the storage key the store writes", () => {
    expect(script).toContain('localStorage.getItem("theme")');
    expect(THEME_STORAGE_KEY).toBe("theme");
  });

  test.each([
    ["dark", "#1c1f22"],
    ["light", "#000000"],
  ])("with %s stored themes the document and the browser chrome", (stored, color) => {
    const { setAttribute, metaColors } = runWith(() => stored);

    expect(setAttribute).toHaveBeenCalledWith("data-theme", stored);
    expect(metaColors).toEqual([[["content", color]], [["content", color]]]);
    expect(HEADER_COLORS[stored as "light" | "dark"]).toBe(color);
  });

  test.each(["system", "sepia", null])("with %s stored leaves the page to the device", (stored) => {
    const { setAttribute, metaColors } = runWith(() => stored);

    expect(setAttribute).not.toHaveBeenCalled();
    expect(metaColors).toEqual([[], []]);
  });

  test("leaves the page alone when storage is blocked", () => {
    const { setAttribute } = runWith(() => {
      throw new Error("blocked");
    });

    expect(setAttribute).not.toHaveBeenCalled();
  });
});
