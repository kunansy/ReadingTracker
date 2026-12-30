// @vitest-environment jsdom
import type { UseQueryResult } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { QueryStateFromResult, QueryStateFromResults } from "./QueryState";

afterEach(cleanup);

function makeQuery<TData, TError = Error>(
  state: Partial<UseQueryResult<TData, TError>>,
): UseQueryResult<TData, TError> {
  return {
    isLoading: false,
    isError: false,
    error: null,
    data: undefined,
    ...state,
  } as UseQueryResult<TData, TError>;
}

describe("QueryStateFromResult", () => {
  it("renders the default loading fallback while loading", () => {
    render(
      <QueryStateFromResult query={makeQuery<string>({ isLoading: true })}>
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByText("Loading…")).toBeTruthy();
  });

  it("renders a custom loading fallback while loading", () => {
    render(
      <QueryStateFromResult
        query={makeQuery<string>({ isLoading: true })}
        loading={<p role="status">Loading items…</p>}
      >
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByRole("status").textContent).toBe("Loading items…");
  });

  it("renders the error message by default when the query fails", () => {
    render(
      <QueryStateFromResult
        query={makeQuery<string>({ isError: true, error: new Error("Database error") })}
      >
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByText("Database error").className).toBe("error");
  });

  it("uses a custom errorRenderer when provided", () => {
    render(
      <QueryStateFromResult
        query={makeQuery<string>({ isError: true, error: new Error("boom") })}
        errorRenderer={(err) => <p role="alert">Failed: {err.message}</p>}
      >
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByRole("alert").textContent).toBe("Failed: boom");
  });

  it("keeps rendering cached data on refetch error when keepDataOnError is set", () => {
    render(
      <QueryStateFromResult
        query={makeQuery<string>({
          isError: true,
          error: new Error("refresh failed"),
          data: "cached",
        })}
        keepDataOnError
      >
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByText("cached")).toBeTruthy();
    expect(screen.queryByText("refresh failed")).toBeNull();
  });

  it("still renders the error when keepDataOnError is set and no data is cached", () => {
    render(
      <QueryStateFromResult
        query={makeQuery<string>({ isError: true, error: new Error("initial failed") })}
        keepDataOnError
      >
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByText("initial failed")).toBeTruthy();
  });

  it("renders empty fallback when data is undefined and not loading or errored", () => {
    const { container } = render(
      <QueryStateFromResult query={makeQuery<string>({})}>
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );
    expect(container.innerHTML).toBe("");

    cleanup();
    render(
      <QueryStateFromResult query={makeQuery<string>({})} empty={<p>Nothing yet</p>}>
        {(data) => <p>{data}</p>}
      </QueryStateFromResult>,
    );
    expect(screen.getByText("Nothing yet")).toBeTruthy();
  });

  it("renders children with data including falsy non-undefined values", () => {
    render(
      <QueryStateFromResult query={makeQuery<string | null>({ data: null })}>
        {(data) => <p>{data === null ? "guest" : data}</p>}
      </QueryStateFromResult>,
    );

    expect(screen.getByText("guest")).toBeTruthy();
  });
});

describe("QueryStateFromResults", () => {
  it("renders loading when any query is loading", () => {
    render(
      <QueryStateFromResults
        queries={[
          makeQuery<string>({ data: "ok" }),
          makeQuery<string>({ isLoading: true }),
          makeQuery<string>({ isError: true, error: new Error("boom") }),
        ]}
      >
        <p>ready</p>
      </QueryStateFromResults>,
    );

    expect(screen.getByText("Loading…")).toBeTruthy();
    expect(screen.queryByText("ready")).toBeNull();
  });

  it("renders the first error when no query is loading", () => {
    render(
      <QueryStateFromResults
        queries={[
          makeQuery<string>({ data: "ok" }),
          makeQuery<string>({ isError: true, error: new Error("first") }),
          makeQuery<string>({ isError: true, error: new Error("second") }),
        ]}
      >
        <p>ready</p>
      </QueryStateFromResults>,
    );

    expect(screen.getByText("first").className).toBe("error");
    expect(screen.queryByText("ready")).toBeNull();
  });

  it("renders children when queries succeed or are disabled", () => {
    render(
      <QueryStateFromResults queries={[makeQuery<string>({ data: "ok" }), makeQuery<string>({})]}>
        <p>ready</p>
      </QueryStateFromResults>,
    );

    expect(screen.getByText("ready")).toBeTruthy();
  });
});
