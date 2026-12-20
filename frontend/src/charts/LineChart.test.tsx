// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { stubResizeObserver } from "../test/charts";
import { LineChart, type Series } from "./LineChart";

const POINTS = [
  { label: "Dec 17", title: "Dec 17, 2026" },
  { label: "Dec 18", title: "Dec 18, 2026" },
  { label: "Dec 19", title: "Dec 19, 2026" },
];
const SERIES: Series[] = [
  { key: "book", name: "Books", slot: 1, values: [0, 40, 90] },
  { key: "lecture", name: "Lectures", slot: 2, values: [0, 300, 450] },
];

function renderChart(props: Partial<Parameters<typeof LineChart>[0]> = {}) {
  const { container } = render(
    <LineChart points={POINTS} series={SERIES} ariaLabel="Total read" {...props} />,
  );
  return {
    container,
    chart: screen.getByRole("slider", { name: "Total read" }),
    ticks: () =>
      [...container.querySelectorAll("text.chart-tick")]
        .filter((label) => label.getAttribute("text-anchor") === "end" && label.hasAttribute("dy"))
        .map((label) => label.textContent),
    tooltip: () => container.querySelector(".chart-tooltip"),
  };
}

describe("LineChart", () => {
  beforeEach(stubResizeObserver);
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("draws a line for every series and names them in the legend", () => {
    const { container } = renderChart();

    expect(container.querySelectorAll("polyline.chart-line")).toHaveLength(2);
    expect(container.querySelector("g.chart-series-2 polyline")).not.toBeNull();
    expect(
      screen.getAllByRole("button").map((button) => [button.textContent, button.ariaPressed]),
    ).toEqual([
      ["Books", "true"],
      ["Lectures", "true"],
    ]);
  });

  test("a click in the legend hides the series and rescales the axis", () => {
    const { container, chart, ticks } = renderChart();
    expect(ticks()).toEqual(["0", "200", "400", "600"]);

    fireEvent.click(screen.getByRole("button", { name: "Lectures" }));

    expect(container.querySelectorAll("polyline.chart-line")).toHaveLength(1);
    expect(ticks()).toEqual(["0", "50", "100"]);
    expect(chart.getAttribute("aria-valuetext")).toBe("Dec 19, 2026, Books 90");

    fireEvent.click(screen.getByRole("button", { name: "Lectures" }));
    expect(container.querySelectorAll("polyline.chart-line")).toHaveLength(2);
  });

  test("the logarithmic scale ticks by powers of ten", () => {
    const { ticks } = renderChart({
      scale: "log",
      series: [
        { key: "book", name: "Books", slot: 1, values: [20_100, 20_140, 20_200] },
        { key: "course", name: "Courses", slot: 5, values: [104, 104, 106] },
      ],
    });

    expect(ticks()).toEqual(["100", "1,000", "10K", "100K"]);
  });

  test("the keyboard moves the crosshair and the tooltip lists every series", () => {
    const { container, chart, tooltip } = renderChart();
    expect(container.querySelector(".chart-crosshair")).toBeNull();

    fireEvent.focus(chart);
    fireEvent.keyDown(chart, { key: "ArrowLeft" });

    expect(container.querySelector(".chart-crosshair")).not.toBeNull();
    expect(tooltip()?.textContent).toBe("Dec 18, 2026Books40Lectures300");
    expect(chart.getAttribute("aria-valuetext")).toBe("Dec 18, 2026, Books 40, Lectures 300");
  });

  test("the pointer picks the nearest point", () => {
    const { chart, tooltip } = renderChart();

    fireEvent.pointerMove(chart, { clientX: 0 });
    expect(tooltip()?.textContent).toContain("Dec 17, 2026");

    fireEvent.pointerMove(chart, { clientX: 5000 });
    expect(tooltip()?.textContent).toContain("Dec 19, 2026");

    fireEvent.pointerLeave(chart);
    expect(tooltip()).toBeNull();
  });

  test("up and down move the crosshair like right and left", () => {
    const { chart } = renderChart();

    fireEvent.focus(chart);
    fireEvent.keyDown(chart, { key: "ArrowDown" });
    expect(chart.getAttribute("aria-valuenow")).toBe("1");

    fireEvent.keyDown(chart, { key: "ArrowUp" });
    expect(chart.getAttribute("aria-valuenow")).toBe("2");
  });

  test("a touch the browser takes over for a scroll leaves no tooltip", () => {
    const { chart, tooltip } = renderChart();

    fireEvent.pointerMove(chart, { clientX: 0 });
    fireEvent.pointerCancel(chart, { pointerType: "touch" });

    expect(tooltip()).toBeNull();
  });

  test("a single point is drawn in the middle", () => {
    const { container } = renderChart({
      points: [POINTS[0] ?? { label: "", title: "" }],
      series: [{ key: "book", name: "Books", slot: 1, values: [5] }],
    });

    const dot = container.querySelector("circle.chart-dot");
    expect(Number(dot?.getAttribute("cx"))).toBeCloseTo(48 + (640 - 64) / 2);
  });

  test("no series leave an empty picture the pointer cannot wake", () => {
    const { container } = render(<LineChart points={[]} series={[]} ariaLabel="Total read" />);
    const chart = screen.getByRole("img", { name: "Total read" });

    fireEvent.pointerMove(chart, { clientX: 100 });

    expect(screen.queryByRole("slider")).toBeNull();
    expect(container.querySelectorAll("polyline")).toHaveLength(0);
    expect(container.querySelector(".chart-crosshair")).toBeNull();
    expect(container.querySelector(".chart-tooltip")).toBeNull();
  });

  test("the legend shows the stroke of every line", () => {
    const { container } = renderChart();

    expect(
      container.querySelectorAll(".chart-legend svg.chart-series-2 line.chart-line"),
    ).toHaveLength(1);
  });
});
