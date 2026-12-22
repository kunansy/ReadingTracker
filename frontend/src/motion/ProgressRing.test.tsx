// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { ProgressRing, progressRatio } from "./ProgressRing";

afterEach(cleanup);

function arc(): SVGCircleElement {
  const element = document.querySelector<SVGCircleElement>(".progress-ring__arc");
  if (!element) {
    throw new Error("arc missing");
  }
  return element;
}

function filledShare(): number {
  const length = Number(arc().getAttribute("stroke-dasharray"));
  return 1 - Number(arc().getAttribute("stroke-dashoffset")) / length;
}

describe("progressRatio", () => {
  test.each([
    [35, 40, 0.875],
    [0, 40, 0],
    [-5, 40, 0],
    [80, 40, 1],
    [10, 0, 0],
    [10, -3, 0],
    [Number.NaN, 40, 0],
  ])("%d of %d is %d", (value, max, expected) => {
    expect(progressRatio(value, max)).toBe(expected);
  });
});

describe("ProgressRing", () => {
  test("is an image named by the caller", () => {
    render(<ProgressRing value={35} max={40} label="Daily goal: 35 of 40 pages" />);

    expect(screen.getByRole("img", { name: "Daily goal: 35 of 40 pages" })).toBeTruthy();
  });

  test("fills the arc in proportion to the value", () => {
    render(<ProgressRing value={10} max={40} label="goal" />);

    expect(filledShare()).toBeCloseTo(0.25);
    expect(screen.getByRole("img").classList.contains("progress-ring--complete")).toBe(false);
  });

  test("marks a reached goal as complete and never overfills", () => {
    render(<ProgressRing value={55} max={40} label="goal" />);

    expect(filledShare()).toBeCloseTo(1);
    expect(screen.getByRole("img").classList.contains("progress-ring--complete")).toBe(true);
  });

  test("stays empty and incomplete without a positive maximum", () => {
    render(<ProgressRing value={5} max={0} label="goal" />);

    expect(filledShare()).toBeCloseTo(0);
    expect(screen.getByRole("img").classList.contains("progress-ring--complete")).toBe(false);
  });

  test("takes its size in pixels of a 16px root", () => {
    render(<ProgressRing value={1} max={2} label="goal" size={64} />);

    expect(screen.getByRole("img").style.width).toBe("4rem");
    expect(screen.getByRole("img").style.height).toBe("4rem");
  });
});
