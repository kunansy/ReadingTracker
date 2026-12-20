// @vitest-environment jsdom
import type { UseQueryResult } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { SlideQuery } from "./SlideParts";

afterEach(cleanup);

function renderQuery(query: Partial<UseQueryResult<string>>) {
  render(
    <SlideQuery query={query as UseQueryResult<string>}>{(data) => <p>{data}</p>}</SlideQuery>,
  );
}

describe("SlideQuery", () => {
  test("marks earlier data when a refetch failed", () => {
    renderQuery({ data: "chart", isRefetchError: true, error: new Error("boom") });

    expect(screen.getByText("chart")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Could not refresh, showing earlier data.");
  });

  test("shows fresh data without a note", () => {
    renderQuery({ data: "chart", isRefetchError: false });

    expect(screen.getByText("chart")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  test("reports a failed first load", () => {
    renderQuery({ data: undefined, error: new Error("boom") });

    expect(screen.getByRole("alert").textContent).toBe("Could not load the chart: boom");
  });
});
