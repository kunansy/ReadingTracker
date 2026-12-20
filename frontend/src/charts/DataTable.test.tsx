// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { DataTable } from "./DataTable";

describe("DataTable", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  test("rows that start with the same cell are all drawn", () => {
    const onError = vi.spyOn(console, "error").mockImplementation(() => undefined);

    const { container } = render(
      <DataTable
        caption="Pages"
        columns={["Date", "Pages"]}
        rows={[
          ["Dec 19, 2026", 10],
          ["Dec 19, 2026", 20],
        ]}
      />,
    );

    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(onError).not.toHaveBeenCalled();
  });
});
