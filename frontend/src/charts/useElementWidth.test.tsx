// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { FALLBACK_WIDTH, useElementWidth } from "./useElementWidth";

function Probe() {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  return (
    <div ref={ref} data-testid="probe">
      {width}
    </div>
  );
}

describe("useElementWidth", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  test("follows the element as it resizes and stops when it is gone", () => {
    const resize: (() => void)[] = [];
    const disconnect = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: () => void) {
          resize.push(callback);
        }
        observe(): void {}
        disconnect = disconnect;
      },
    );
    const clientWidth = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(0);

    const { unmount } = render(<Probe />);
    expect(screen.getByTestId("probe").textContent).toBe(String(FALLBACK_WIDTH));

    clientWidth.mockReturnValue(900);
    act(() => resize.forEach((callback) => callback()));
    expect(screen.getByTestId("probe").textContent).toBe("900");

    unmount();
    expect(disconnect).toHaveBeenCalledOnce();
  });
});
