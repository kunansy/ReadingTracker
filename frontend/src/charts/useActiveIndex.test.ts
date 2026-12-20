// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import type { KeyboardEvent } from "react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { useActiveIndex, type ArrowSteps } from "./useActiveIndex";

const WEEK_STEPS: ArrowSteps = { ArrowLeft: -7, ArrowRight: 7, ArrowUp: -1, ArrowDown: 1 };

function key(name: string, modifiers: Partial<KeyboardEvent> = {}) {
  const preventDefault = vi.fn();
  const event = { key: name, preventDefault, ...modifiers } as unknown as KeyboardEvent;
  return { event, preventDefault };
}

function renderIndex(count: number, steps?: ArrowSteps) {
  const hook = renderHook(({ size }: { size: number }) => useActiveIndex(size, steps), {
    initialProps: { size: count },
  });
  const press = (name: string, modifiers: Partial<KeyboardEvent> = {}) => {
    const { event, preventDefault } = key(name, modifiers);
    act(() => hook.result.current.onKeyDown(event));
    return preventDefault;
  };
  return { ...hook, press };
}

describe("useActiveIndex", () => {
  afterEach(cleanup);

  test("a chart without marks never gets an active one", () => {
    const { result, press } = renderIndex(0);

    act(() => result.current.setActive(-1));
    expect(result.current.active).toBeNull();

    act(() => result.current.setActive(3));
    expect(result.current.active).toBeNull();

    act(() => result.current.onFocus());
    const preventDefault = press("ArrowLeft");
    expect(result.current.active).toBeNull();
    expect(result.current.cursor).toBe(0);
    expect(preventDefault).not.toHaveBeenCalled();
  });

  test("an index outside the marks is brought to the nearest one", () => {
    const { result } = renderIndex(3);

    act(() => result.current.setActive(99));
    expect(result.current.active).toBe(2);

    act(() => result.current.setActive(-4));
    expect(result.current.active).toBe(0);

    act(() => result.current.setActive(null));
    expect(result.current.active).toBeNull();
  });

  test("the keyboard walks on from the last mark after the chart got shorter", () => {
    const { result, rerender, press } = renderIndex(5);
    act(() => result.current.setActive(4));

    rerender({ size: 2 });
    press("ArrowLeft");

    expect(result.current.active).toBe(0);
  });

  test("up and down walk like right and left", () => {
    const { result, press } = renderIndex(4);
    act(() => result.current.setActive(1));

    expect(press("ArrowUp")).toHaveBeenCalledOnce();
    expect(result.current.active).toBe(2);

    press("ArrowDown");
    press("ArrowDown");
    press("ArrowDown");
    expect(result.current.active).toBe(0);
  });

  test.each(["metaKey", "altKey", "ctrlKey"] as const)(
    "an arrow pressed with %s is left to the browser",
    (modifier) => {
      const { result, press } = renderIndex(3);
      act(() => result.current.setActive(1));

      const preventDefault = press("ArrowLeft", { [modifier]: true });

      expect(preventDefault).not.toHaveBeenCalled();
      expect(result.current.active).toBe(1);
    },
  );

  test("the steps of the arrows are set by the chart", () => {
    const { result, press } = renderIndex(27, WEEK_STEPS);
    act(() => result.current.setActive(26));

    press("ArrowLeft");
    expect(result.current.active).toBe(19);

    press("ArrowUp");
    expect(result.current.active).toBe(18);

    press("ArrowDown");
    press("ArrowRight");
    expect(result.current.active).toBe(26);

    press("ArrowRight");
    expect(result.current.active).toBe(26);

    press("Home");
    press("ArrowLeft");
    expect(result.current.active).toBe(0);
  });
});
