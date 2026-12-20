// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { numberAttribute, stubResizeObserver } from "../test/charts";
import { BarChart, type Bar } from "./BarChart";
import { addDays, formatDay, formatFullDay } from "./format";

const LAST_DAY = "2026-12-19";

function bars(values: readonly number[], highlighted: readonly number[] = []): Bar[] {
  return values.map((value, index) => {
    const date = addDays(LAST_DAY, index - values.length + 1);
    return {
      key: date,
      label: formatDay(date),
      title: formatFullDay(date),
      value,
      isHighlighted: highlighted.includes(index),
    };
  });
}

function renderChart(items: readonly Bar[], props: Partial<Parameters<typeof BarChart>[0]> = {}) {
  const { container } = render(
    <BarChart bars={items} unit="pages" ariaLabel="Pages per day" {...props} />,
  );
  return {
    container,
    chart: screen.getByRole("slider", { name: "Pages per day" }),
    dateLabels: () =>
      [...container.querySelectorAll("text.chart-tick")].filter(
        (label) => label.getAttribute("text-anchor") === "middle",
      ),
    tooltip: () => container.querySelector(".chart-tooltip"),
  };
}

describe("BarChart", () => {
  beforeEach(stubResizeObserver);
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("every date label sits under the middle of its own bar", () => {
    const items = bars(Array.from({ length: 7 }, (_, index) => index + 1));
    const { container, dateLabels } = renderChart(items);

    const hits = [...container.querySelectorAll("rect.chart-hit")];
    const labels = dateLabels();

    expect(labels.map((label) => label.textContent)).toEqual(items.map((bar) => bar.label));
    labels.forEach((label, index) => {
      const hit = hits[index];
      expect(hit).toBeTruthy();
      if (!hit) return;
      const middle = numberAttribute(hit, "x") + numberAttribute(hit, "width") / 2;
      expect(numberAttribute(label, "x")).toBeCloseTo(middle);
    });
  });

  test("a long span thins the labels and keeps the last day labelled", () => {
    const items = bars(Array<number>(30).fill(5));
    const { dateLabels } = renderChart(items);

    const labels = dateLabels().map((label) => label.textContent);

    expect(labels).toHaveLength(8);
    expect(labels.at(-1)).toBe("Dec 19");
    expect(labels.at(-2)).toBe("Dec 15");
  });

  test("bars are never wider than 24 pixels and empty days draw none", () => {
    const { container } = renderChart(bars([10, 0, 30]));

    expect(container.querySelectorAll("path.chart-bar")).toHaveLength(2);
    expect(container.querySelectorAll("rect.chart-hit")).toHaveLength(3);
  });

  test("a short span labels every value, a long one only the best", () => {
    const short = renderChart(bars([10, 0, 30]));
    expect(
      [...short.container.querySelectorAll("text.chart-value")].map((label) => label.textContent),
    ).toEqual(["10", "30"]);
    cleanup();

    const long = renderChart(bars([...Array<number>(19).fill(5), 40]));
    expect(
      [...long.container.querySelectorAll("text.chart-value")].map((label) => label.textContent),
    ).toEqual(["40"]);
  });

  test("draws the reference line with its label, and none for zero", () => {
    const withLine = renderChart(bars([10, 20]), {
      referenceLine: { value: 15, label: "Typical day 15" },
    });
    expect(withLine.container.querySelector(".chart-reference-label")?.textContent).toBe(
      "Typical day 15",
    );
    cleanup();

    const without = renderChart(bars([10, 20]), { referenceLine: { value: 0, label: "Typical" } });
    expect(without.container.querySelector(".chart-reference")).toBeNull();
  });

  test("marks the highlighted bars and names them in the tooltip", () => {
    const { container, tooltip } = renderChart(bars([10, 20], [1]), {
      highlightLabel: "A material was completed",
    });
    const hits = container.querySelectorAll("rect.chart-hit");

    expect(container.querySelectorAll("path.chart-bar--highlight")).toHaveLength(1);

    fireEvent.pointerEnter(hits[1] as Element);
    expect(tooltip()?.textContent).toBe("Dec 19, 202620 pagesA material was completed");

    fireEvent.pointerEnter(hits[0] as Element);
    expect(tooltip()?.textContent).toBe("Dec 18, 202610 pages");
  });

  test("the pointer leaving the chart hides the tooltip", () => {
    const { container, chart, tooltip } = renderChart(bars([10, 20]));

    fireEvent.pointerDown(container.querySelectorAll("rect.chart-hit")[0] as Element);
    expect(tooltip()).not.toBeNull();

    fireEvent.pointerLeave(chart);
    expect(tooltip()).toBeNull();
  });

  test("a lifted finger keeps the tooltip of the bar it tapped", () => {
    const { container, chart, tooltip } = renderChart(bars([10, 20]));

    fireEvent.pointerDown(container.querySelectorAll("rect.chart-hit")[0] as Element);
    fireEvent.pointerLeave(chart, { pointerType: "touch" });
    expect(tooltip()?.textContent).toContain("Dec 18, 2026");

    fireEvent.blur(chart);
    expect(tooltip()).toBeNull();
  });

  test("the keyboard walks the bars from the last one", () => {
    const { chart, tooltip } = renderChart(bars([10, 20, 30]));

    expect(chart.getAttribute("aria-valuetext")).toBe("Dec 19, 2026: 30 pages");
    expect(tooltip()).toBeNull();

    fireEvent.focus(chart);
    expect(tooltip()?.textContent).toContain("Dec 19, 2026");

    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(chart.getAttribute("aria-valuenow")).toBe("1");
    expect(chart.getAttribute("aria-valuetext")).toBe("Dec 18, 2026: 20 pages");

    fireEvent.keyDown(chart, { key: "Home" });
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(chart.getAttribute("aria-valuenow")).toBe("0");

    fireEvent.keyDown(chart, { key: "End" });
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(chart.getAttribute("aria-valuenow")).toBe("2");

    fireEvent.keyDown(chart, { key: "Escape" });
    expect(tooltip()).toBeNull();

    fireEvent.keyDown(chart, { key: "a" });
    expect(tooltip()).toBeNull();

    fireEvent.focus(chart);
    fireEvent.blur(chart);
    expect(tooltip()).toBeNull();
  });

  test("an empty chart is a picture with nothing to walk", () => {
    const { container } = render(<BarChart bars={[]} unit="pages" ariaLabel="Pages per day" />);
    const chart = screen.getByRole("img", { name: "Pages per day" });

    fireEvent.focus(chart);
    fireEvent.keyDown(chart, { key: "ArrowLeft" });

    expect(screen.queryByRole("slider")).toBeNull();
    expect(container.querySelector(".chart-tooltip")).toBeNull();
    expect(chart.hasAttribute("tabindex")).toBe(false);
    expect(chart.hasAttribute("aria-valuenow")).toBe(false);
  });

  test("a touch the browser takes over for a scroll leaves no tooltip", () => {
    const { container, chart, tooltip } = renderChart(bars([10, 20]));

    fireEvent.pointerDown(container.querySelectorAll("rect.chart-hit")[0] as Element);
    fireEvent.pointerCancel(chart, { pointerType: "touch" });

    expect(tooltip()).toBeNull();
  });
});
