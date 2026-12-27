import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { useResettableState } from "./useResettableState";

afterEach(cleanup);

describe("useResettableState", () => {
  it("keeps what was set while the key stays", () => {
    const { result, rerender } = renderHook(() => useResettableState("initial"));
    act(() => {
      result.current[1]("set");
    });

    rerender();

    expect(result.current[0]).toBe("set");
  });

  it("goes back to the initial value on a new key", () => {
    const { result, rerender } = renderHook(({ page }) => useResettableState("closed", page), {
      initialProps: { page: 1 },
    });
    act(() => {
      result.current[1]("open");
    });

    rerender({ page: 2 });
    expect(result.current[0]).toBe("closed");

    rerender({ page: 1 });
    expect(result.current[0]).toBe("closed");
  });

  it("follows the initial value when it is the key", () => {
    const { result, rerender } = renderHook(({ value }) => useResettableState(value), {
      initialProps: { value: "a" },
    });
    act(() => {
      result.current[1]("typed");
    });

    rerender({ value: "b" });

    expect(result.current[0]).toBe("b");
  });
});
