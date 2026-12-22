// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { ProgressBar, progressRatio } from "./ProgressBar";

describe("progressRatio", () => {
  test.each([
    [0, 10, 0],
    [5, 10, 0.5],
    [10, 10, 1],
    [15, 10, 1],
    [-5, 10, 0],
    [5, 0, 0],
    [5, -1, 0],
    [Number.NaN, 10, 0],
  ])("%d of %d is %d", (value, max, ratio) => {
    expect(progressRatio(value, max)).toBe(ratio);
  });
});

describe("ProgressBar", () => {
  afterEach(cleanup);

  test("reports its share and its text", () => {
    render(<ProgressBar value={3} max={12} label="Notes" valueText="3 of 12 notes." />);

    const bar = screen.getByRole("progressbar", { name: "Notes" });
    expect(bar.getAttribute("aria-valuenow")).toBe("25");
    expect(bar.getAttribute("aria-valuetext")).toBe("3 of 12 notes.");
    expect((bar.firstElementChild as HTMLElement).style.transform).toBe("scaleX(0.25)");
    expect(bar.className).toBe("progress-bar");
  });

  test("a complete bar is marked", () => {
    render(<ProgressBar value={12} max={12} label="Notes" valueText="Done." isComplete />);

    expect(screen.getByRole("progressbar").className).toBe("progress-bar progress-bar--complete");
  });
});
