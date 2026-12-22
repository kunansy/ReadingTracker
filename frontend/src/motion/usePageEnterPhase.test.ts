// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { describe, expect, test } from "vitest";

import { usePageEnterPhase } from "./usePageEnterPhase";

describe("usePageEnterPhase", () => {
  test("keeps the phase while the path stays", () => {
    const { result, rerender } = renderHook(({ path }) => usePageEnterPhase(path), {
      initialProps: { path: "/notes" },
    });

    rerender({ path: "/notes" });

    expect(result.current).toBe("a");
  });

  test("alternates the phase on every path change", () => {
    const { result, rerender } = renderHook(({ path }) => usePageEnterPhase(path), {
      initialProps: { path: "/notes" },
    });

    rerender({ path: "/notes/add" });
    expect(result.current).toBe("b");

    rerender({ path: "/notes/graph" });
    expect(result.current).toBe("a");
  });
});
