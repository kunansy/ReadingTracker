// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import { StreakFlame } from "./StreakFlame";

afterEach(cleanup);

function flame(container: HTMLElement): SVGElement {
  const element = container.querySelector<SVGElement>("svg.streak-flame");
  if (!element) {
    throw new Error("flame missing");
  }
  return element;
}

describe("StreakFlame", () => {
  test("is hidden from assistive technology", () => {
    const { container } = render(<StreakFlame isLit />);

    expect(flame(container).getAttribute("aria-hidden")).toBe("true");
  });

  test("is lit while the streak lasts", () => {
    const { container } = render(<StreakFlame isLit />);

    expect(flame(container).classList.contains("streak-flame--lit")).toBe(true);
  });

  test("is muted without a streak", () => {
    const { container } = render(<StreakFlame isLit={false} />);

    expect(flame(container).classList.contains("streak-flame--lit")).toBe(false);
  });
});
