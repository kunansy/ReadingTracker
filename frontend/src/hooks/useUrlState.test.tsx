// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { useUrlState } from "./useUrlState";

const readQuery = (params: URLSearchParams) => params.get("q") ?? "";

afterEach(cleanup);

describe("useUrlState", () => {
  it("starts from the URL", () => {
    const { result } = renderHook(() => useUrlState(new URLSearchParams("q=first"), readQuery));

    expect(result.current[0]).toBe("first");
  });

  it("keeps an edit while the URL stays the same", () => {
    const { result, rerender } = renderHook(
      ({ search }) => useUrlState(new URLSearchParams(search), readQuery),
      { initialProps: { search: "q=first" } },
    );

    act(() => {
      result.current[1]("draft");
    });
    rerender({ search: "q=first" });

    expect(result.current[0]).toBe("draft");
  });

  it("drops the edit when the URL changes", () => {
    const { result, rerender } = renderHook(
      ({ search }) => useUrlState(new URLSearchParams(search), readQuery),
      { initialProps: { search: "q=first" } },
    );
    act(() => {
      result.current[1]("draft");
    });

    rerender({ search: "q=second" });

    expect(result.current[0]).toBe("second");
  });
});
