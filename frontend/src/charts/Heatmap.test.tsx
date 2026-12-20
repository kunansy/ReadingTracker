// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { stubResizeObserver } from "../test/charts";
import { Heatmap, levelBorders, levelOf } from "./Heatmap";

describe("levels", () => {
  test("borders are the quartiles of the days with pages", () => {
    expect(levelBorders([0, 10, 20, 30, 40, 0, 50, 60, 70, 80])).toEqual([20, 40, 60, 80]);
  });

  test("no reading gives no borders", () => {
    expect(levelBorders([0, 0])).toEqual([]);
    expect(levelBorders([])).toEqual([]);
  });

  test.each([
    [0, 0],
    [-3, 0],
    [1, 1],
    [20, 1],
    [21, 2],
    [60, 3],
    [80, 4],
    [500, 4],
  ])("%d pages are level %d", (pages, level) => {
    expect(levelOf(pages, [20, 40, 60, 80])).toBe(level);
  });

  test("the best of a few days of reading is the darkest", () => {
    expect(levelOf(5, levelBorders([5]))).toBe(4);
    expect(levelOf(40, levelBorders([10, 40]))).toBe(4);
    expect(levelOf(10, levelBorders([10, 40]))).toBe(2);
  });
});

describe("Heatmap", () => {
  beforeEach(stubResizeObserver);
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  // 2026-12-19 is a Saturday, 2026-11-23 a Monday: four whole weeks but one day.
  const DAYS = [
    { date: "2026-12-19", pages: 40, notes: 2 },
    { date: "2026-12-18", pages: 10, notes: 0 },
    { date: "2026-11-23", pages: 0, notes: 1 },
  ];

  function renderHeatmap(start = "2026-11-23") {
    const { container } = render(
      <Heatmap start={start} stop="2026-12-19" days={DAYS} ariaLabel="Activity" />,
    );
    return { container, chart: screen.getByRole("slider", { name: "Activity" }) };
  }

  test("draws a cell for every day from the first Monday to the last day", () => {
    const { container } = renderHeatmap();

    const cells = container.querySelectorAll("rect.heatmap-cell");
    expect(cells).toHaveLength(27);
    expect(cells[26]?.classList.contains("heatmap-level-4")).toBe(true);
    expect(cells[25]?.classList.contains("heatmap-level-2")).toBe(true);
    expect(cells[0]?.classList.contains("heatmap-level-0")).toBe(true);
  });

  test("marks the days with a note", () => {
    const { container } = renderHeatmap();

    expect(container.querySelectorAll("circle.heatmap-note")).toHaveLength(2);
  });

  test("a start in the middle of a week still opens on its Monday", () => {
    const { container } = renderHeatmap("2026-11-26");

    expect(container.querySelectorAll("rect.heatmap-cell")).toHaveLength(27);
  });

  test("a narrow screen folds the year into rows and keeps every day", () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(300);
    const { container } = render(
      <Heatmap start="2025-12-15" stop="2026-12-19" days={DAYS} ariaLabel="Activity" />,
    );

    // 53 weeks but one day, 19 fit: three rows of 18 weeks.
    const cells = [...container.querySelectorAll("rect.heatmap-cell")];
    expect(cells).toHaveLength(53 * 7 - 1);
    const tops = new Set(
      cells.filter((_, index) => index % 7 === 0).map((cell) => cell.getAttribute("y")),
    );
    expect(tops.size).toBe(3);
    const right = Math.max(
      ...cells.map((cell) => Number(cell.getAttribute("x")) + Number(cell.getAttribute("width"))),
    );
    expect(right).toBeLessThanOrEqual(300);
    expect(
      [...container.querySelectorAll("text.chart-tick")].filter(
        (label) => label.textContent === "Mon",
      ),
    ).toHaveLength(3);
    vi.restoreAllMocks();
  });

  test("labels the month over its first week", () => {
    const { container } = renderHeatmap();

    const months = [...container.querySelectorAll("text.chart-tick")]
      .map((label) => label.textContent)
      .filter((label) => !["Mon", "Wed", "Fri"].includes(label));
    expect(months).toEqual(["Dec"]);
  });

  test("the keyboard and the pointer read a day out", () => {
    const { container, chart } = renderHeatmap();
    const tooltip = () => container.querySelector(".chart-tooltip")?.textContent;

    expect(chart.getAttribute("aria-valuetext")).toBe("Dec 19, 2026: 40 pages, 2 notes");

    fireEvent.focus(chart);
    expect(tooltip()).toBe("Dec 19, 202640 pages2 notes");

    fireEvent.keyDown(chart, { key: "ArrowUp" });
    expect(tooltip()).toBe("Dec 18, 202610 pages");

    fireEvent.pointerOver(container.querySelectorAll("rect.heatmap-cell")[0] as Element);
    expect(tooltip()).toBe("Nov 23, 20260 pages1 note");

    fireEvent.pointerDown(container.querySelectorAll("rect.heatmap-cell")[26] as Element);
    expect(tooltip()).toBe("Dec 19, 202640 pages2 notes");

    fireEvent.pointerOver(container.querySelector("text.chart-tick") as Element);
    expect(tooltip()).toBe("Dec 19, 202640 pages2 notes");

    fireEvent.pointerLeave(chart);
    expect(tooltip()).toBeUndefined();
  });

  test("left and right walk by a week, up and down by a day", () => {
    const { chart } = renderHeatmap();
    const day = () => chart.getAttribute("aria-valuetext")?.split(":")[0];

    fireEvent.focus(chart);
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(day()).toBe("Dec 12, 2026");

    fireEvent.keyDown(chart, { key: "ArrowUp" });
    expect(day()).toBe("Dec 11, 2026");

    fireEvent.keyDown(chart, { key: "ArrowDown" });
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(day()).toBe("Dec 19, 2026");

    fireEvent.keyDown(chart, { key: "ArrowLeft", altKey: true });
    expect(day()).toBe("Dec 19, 2026");
  });

  test("a touch the browser takes over for a scroll leaves no tooltip", () => {
    const { container, chart } = renderHeatmap();

    fireEvent.pointerDown(container.querySelectorAll("rect.heatmap-cell")[0] as Element);
    fireEvent.pointerCancel(chart, { pointerType: "touch" });

    expect(container.querySelector(".chart-tooltip")).toBeNull();
  });

  test("a year without a readable border draws no cells", () => {
    const { container } = render(
      <Heatmap start="soon" stop="2026-12-19" days={DAYS} ariaLabel="Activity" />,
    );

    expect(container.querySelectorAll("rect.heatmap-cell")).toHaveLength(0);
    expect(screen.getByRole("img", { name: "Activity" })).toBeTruthy();
  });
});
