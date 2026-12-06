// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useSpellChecker } from "./useSpellChecker";

const DEBOUNCE_MS = 750;

function stubSpeller(errata: Array<{ word: string; s?: string[] }>) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) =>
    Promise.resolve(new Response(JSON.stringify(errata), { status: 200 })),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function passDebounce() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(DEBOUNCE_MS);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useSpellChecker", () => {
  it("checks the text after the debounce", async () => {
    const fetchMock = stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result } = renderHook(() => useSpellChecker("helo world", vi.fn(), true));

    await passDebounce();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(result.current.spellErrors).toEqual([{ word: "helo", suggestions: ["hello"] }]);
  });

  it("sends nothing when disabled", async () => {
    const fetchMock = stubSpeller([]);
    renderHook(() => useSpellChecker("helo world", vi.fn(), false));

    await passDebounce();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("drops the found errors once disabled", async () => {
    stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result, rerender } = renderHook(
      ({ enabled }) => useSpellChecker("helo world", vi.fn(), enabled),
      { initialProps: { enabled: true } },
    );
    await passDebounce();

    rerender({ enabled: false });

    expect(result.current.spellErrors).toEqual([]);
  });

  it("does not restart the check when only the setter identity changes", async () => {
    const fetchMock = stubSpeller([]);
    const { rerender } = renderHook(() => useSpellChecker("helo world", () => {}, true));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(DEBOUNCE_MS - 100);
    });
    rerender();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("replaces whole words only", async () => {
    stubSpeller([{ word: "кот", s: ["кит"] }]);
    const setContent = vi.fn();
    const { result } = renderHook(() => useSpellChecker("кот и котёнок, кот.", setContent, true));
    await passDebounce();

    act(() => {
      result.current.replaceWord(result.current.spellErrors[0]!, "кит");
    });

    expect(setContent).toHaveBeenCalledWith("кит и котёнок, кит.");
  });

  it("treats the misspelled word as text, not as a pattern", async () => {
    stubSpeller([{ word: "a.b", s: ["ab"] }]);
    const setContent = vi.fn();
    const { result } = renderHook(() => useSpellChecker("a.b axb", setContent, true));
    await passDebounce();

    act(() => {
      result.current.replaceWord(result.current.spellErrors[0]!, "ab");
    });

    expect(setContent).toHaveBeenCalledWith("ab axb");
  });
});
