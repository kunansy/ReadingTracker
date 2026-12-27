import { cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { useLoadedOnce } from "./useLoadedOnce";

afterEach(cleanup);

interface LoadState {
  data: string | undefined;
  isFetching: boolean;
  isFetchedAfterMount: boolean;
}

const EMPTY: LoadState = { data: undefined, isFetching: true, isFetchedAfterMount: false };
const STALE: LoadState = { data: "stale", isFetching: true, isFetchedAfterMount: false };
const SETTLED: LoadState = { data: "note", isFetching: false, isFetchedAfterMount: false };

describe("useLoadedOnce", () => {
  it("is false until the first data arrives", () => {
    const { result, rerender } = renderHook((query) => useLoadedOnce(query), {
      initialProps: EMPTY,
    });
    expect(result.current).toBe(false);

    rerender({ data: "note", isFetching: false, isFetchedAfterMount: true });

    expect(result.current).toBe(true);
  });

  it("is true at once for data that is not being refetched", () => {
    const { result } = renderHook(() => useLoadedOnce(SETTLED));

    expect(result.current).toBe(true);
  });

  it("waits for the refetch of data that was stale on the mount", () => {
    const { result, rerender } = renderHook((query) => useLoadedOnce(query), {
      initialProps: STALE,
    });
    expect(result.current).toBe(false);

    rerender({ data: "fresh", isFetching: false, isFetchedAfterMount: true });

    expect(result.current).toBe(true);
  });

  it("stays true through a later refetch", () => {
    const { result, rerender } = renderHook((query) => useLoadedOnce(query), {
      initialProps: SETTLED,
    });

    rerender({ data: "note", isFetching: true, isFetchedAfterMount: false });

    expect(result.current).toBe(true);
  });

  it("stays false while there is no data", () => {
    const { result, rerender } = renderHook((query) => useLoadedOnce(query), {
      initialProps: EMPTY,
    });

    rerender({ data: undefined, isFetching: false, isFetchedAfterMount: true });

    expect(result.current).toBe(false);
  });
});
