import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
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

function renderChecker<Result, Props>(
  callback: (props: Props) => Result,
  options: { initialProps?: Props } = {},
) {
  // The retries of the client in the app must not repeat the check.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 3 } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return renderHook(callback, { ...options, wrapper });
}

/** A checker of a text that is edited. */
function renderEdited(content: string, setContent = vi.fn()) {
  return renderChecker(
    (props: { content: string; isEnabled: boolean }) =>
      useSpellChecker(props.content, setContent, props.isEnabled),
    { initialProps: { content, isEnabled: true } },
  );
}

async function passDebounce() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(DEBOUNCE_MS);
  });
  // The request starts once the settled text is rendered; the answer comes on the next timer.
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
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
    const { result } = renderChecker(() => useSpellChecker("helo world", vi.fn(), true));

    await passDebounce();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(result.current.spellErrors).toEqual([{ word: "helo", suggestions: ["hello"] }]);
  });

  it("sends nothing when disabled", async () => {
    const fetchMock = stubSpeller([]);
    renderChecker(() => useSpellChecker("helo world", vi.fn(), false));

    await passDebounce();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("drops the found errors once disabled", async () => {
    stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result, rerender } = renderChecker(
      ({ enabled }) => useSpellChecker("helo world", vi.fn(), enabled),
      { initialProps: { enabled: true } },
    );
    await passDebounce();

    rerender({ enabled: false });

    expect(result.current.spellErrors).toEqual([]);
  });

  it("does not restart the check when only the setter identity changes", async () => {
    const fetchMock = stubSpeller([]);
    const { rerender } = renderChecker(() => useSpellChecker("helo world", () => {}, true));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(DEBOUNCE_MS - 100);
    });
    rerender();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("waits for the debounce once enabled", async () => {
    const fetchMock = stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result, rerender } = renderEdited("helo world");
    rerender({ content: "helo world", isEnabled: false });
    await passDebounce();

    rerender({ content: "helo world", isEnabled: true });
    expect(fetchMock).not.toHaveBeenCalled();

    await passDebounce();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(result.current.spellErrors).toHaveLength(1);
  });

  it("sends nothing for a blank text and drops the errors of the erased one", async () => {
    const fetchMock = stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result, rerender } = renderEdited("helo world");
    await passDebounce();

    rerender({ content: "  ", isEnabled: true });
    expect(result.current.spellErrors).toEqual([]);

    await passDebounce();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("keeps the errors while the edited text is being checked", async () => {
    stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result, rerender } = renderEdited("helo world");
    await passDebounce();
    let answer: (response: Response) => void = () => {};
    vi.stubGlobal(
      "fetch",
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );

    rerender({ content: "helo world wrld", isEnabled: true });
    await passDebounce();
    expect(result.current.spellErrors.map(({ word }) => word)).toEqual(["helo"]);

    await act(async () => {
      answer(new Response(JSON.stringify([{ word: "wrld", s: [] }])));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.spellErrors.map(({ word }) => word)).toEqual(["wrld"]);
  });

  it("aborts the check of a text that has been edited", async () => {
    const fetchMock = vi.fn((_url: string, _init?: RequestInit) => new Promise<Response>(() => {}));
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = renderEdited("helo");
    await passDebounce();

    rerender({ content: "helo world", isEnabled: true });
    await passDebounce();

    expect(fetchMock.mock.calls.map(([, init]) => init?.signal?.aborted)).toEqual([true, false]);
  });

  it("shows no errors and does not repeat the request when the check fails", async () => {
    stubSpeller([{ word: "helo", s: ["hello"] }]);
    const { result, rerender } = renderEdited("helo");
    await passDebounce();
    const failing = vi.fn(() => Promise.resolve(new Response(null, { status: 500 })));
    vi.stubGlobal("fetch", failing);

    rerender({ content: "helo world", isEnabled: true });
    await passDebounce();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });

    expect(failing).toHaveBeenCalledTimes(1);
    expect(result.current.spellErrors).toEqual([]);
  });

  it("drops the error of a replaced word without waiting for the next check", async () => {
    stubSpeller([
      { word: "helo", s: ["hello"] },
      { word: "wrld", s: ["world"] },
    ]);
    const setContent = vi.fn();
    const { result, rerender } = renderEdited("helo wrld", setContent);
    await passDebounce();

    act(() => {
      result.current.replaceWord(result.current.spellErrors[0]!, "hello");
    });
    rerender({ content: String(setContent.mock.lastCall?.[0]), isEnabled: true });

    expect(result.current.spellErrors.map(({ word }) => word)).toEqual(["wrld"]);
  });

  it("replaces whole words only", async () => {
    stubSpeller([{ word: "кот", s: ["кит"] }]);
    const setContent = vi.fn();
    const { result } = renderChecker(() =>
      useSpellChecker("кот и котёнок, кот.", setContent, true),
    );
    await passDebounce();

    act(() => {
      result.current.replaceWord(result.current.spellErrors[0]!, "кит");
    });

    expect(setContent).toHaveBeenCalledWith("кит и котёнок, кит.");
  });

  it("treats the misspelled word as text, not as a pattern", async () => {
    stubSpeller([{ word: "a.b", s: ["ab"] }]);
    const setContent = vi.fn();
    const { result } = renderChecker(() => useSpellChecker("a.b axb", setContent, true));
    await passDebounce();

    act(() => {
      result.current.replaceWord(result.current.spellErrors[0]!, "ab");
    });

    expect(setContent).toHaveBeenCalledWith("ab axb");
  });
});
