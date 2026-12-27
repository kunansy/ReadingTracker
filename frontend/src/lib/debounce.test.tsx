import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { useDebounce } from "./debounce";

const DELAY_MS = 300;

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function renderDebounced(initial: string) {
  return renderHook(({ value }) => useDebounce(value, DELAY_MS), {
    initialProps: { value: initial },
  });
}

describe("useDebounce", () => {
  test("gives the initial value at once", () => {
    const { result } = renderDebounced("a");

    expect(result.current).toBe("a");
  });

  test("gives the other initial value until the first one has settled", () => {
    const { result } = renderHook(() => useDebounce("a", DELAY_MS, ""));
    expect(result.current).toBe("");

    act(() => {
      vi.advanceTimersByTime(DELAY_MS);
    });
    expect(result.current).toBe("a");
  });

  test("keeps the old value until the delay has passed", () => {
    const { result, rerender } = renderDebounced("a");

    rerender({ value: "ab" });
    act(() => {
      vi.advanceTimersByTime(DELAY_MS - 1);
    });
    expect(result.current).toBe("a");

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current).toBe("ab");
  });

  test("restarts the delay on every change, so only the last value comes through", () => {
    const { result, rerender } = renderDebounced("a");

    rerender({ value: "ab" });
    act(() => {
      vi.advanceTimersByTime(DELAY_MS - 1);
    });
    rerender({ value: "abc" });
    act(() => {
      vi.advanceTimersByTime(DELAY_MS - 1);
    });
    expect(result.current).toBe("a");

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current).toBe("abc");
  });
});
