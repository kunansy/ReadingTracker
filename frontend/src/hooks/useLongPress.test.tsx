// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { LONG_PRESS_MS, MOVE_TOLERANCE_PX, useLongPress } from "./useLongPress";

interface TargetProps {
  onLongPress: (point: { x: number; y: number }) => void;
  onClick: () => void;
}

function Target({ onLongPress, onClick }: TargetProps) {
  const bind = useLongPress();
  return (
    <div data-testid="target" onClick={onClick} {...bind(onLongPress)}>
      item
      <button type="button">inner</button>
    </div>
  );
}

function setup() {
  const onLongPress = vi.fn();
  const onClick = vi.fn();
  render(<Target onLongPress={onLongPress} onClick={onClick} />);
  return { onLongPress, onClick, target: screen.getByTestId("target") };
}

const TOUCH = { pointerType: "touch", clientX: 100, clientY: 200 };

type PointerInit = typeof TOUCH;

// jsdom has no PointerEvent, so fireEvent.pointer* would drop pointerType and the coordinates.
function pointer(type: string, target: HTMLElement, init: PointerInit = TOUCH) {
  const event = new MouseEvent(type, {
    bubbles: true,
    clientX: init.clientX,
    clientY: init.clientY,
  });
  Object.defineProperty(event, "pointerType", { value: init.pointerType });
  fireEvent(target, event);
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("useLongPress", () => {
  test("fires with the touch point after the press is held", () => {
    const { onLongPress, target } = setup();

    pointer("pointerdown", target);
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).toHaveBeenCalledExactlyOnceWith({ x: 100, y: 200 });
  });

  test("does not fire when the finger is lifted early", () => {
    const { onLongPress, target } = setup();

    pointer("pointerdown", target);
    vi.advanceTimersByTime(LONG_PRESS_MS - 1);
    pointer("pointerup", target);
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).not.toHaveBeenCalled();
  });

  test("does not fire when the finger moves past the tolerance", () => {
    const { onLongPress, target } = setup();

    pointer("pointerdown", target);
    pointer("pointermove", target, { ...TOUCH, clientY: 200 + MOVE_TOLERANCE_PX + 1 });
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).not.toHaveBeenCalled();
  });

  test("still fires after a move within the tolerance", () => {
    const { onLongPress, target } = setup();

    pointer("pointerdown", target);
    pointer("pointermove", target, { ...TOUCH, clientY: 200 + MOVE_TOLERANCE_PX });
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).toHaveBeenCalledTimes(1);
  });

  test("does not fire when the browser cancels the pointer to scroll", () => {
    const { onLongPress, target } = setup();

    pointer("pointerdown", target);
    pointer("pointercancel", target);
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).not.toHaveBeenCalled();
  });

  test("ignores a held mouse button", () => {
    const { onLongPress, target } = setup();

    pointer("pointerdown", target, { ...TOUCH, pointerType: "mouse" });
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).not.toHaveBeenCalled();
  });

  test("swallows the click that ends a long press, and only that one", () => {
    const { onClick, target } = setup();

    pointer("pointerdown", target);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    fireEvent.click(target, { detail: 1 });
    expect(onClick).not.toHaveBeenCalled();

    fireEvent.click(target, { detail: 1 });
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  test("lets a keyboard click through when the touch click never arrived", () => {
    const { onClick, target } = setup();

    pointer("pointerdown", target);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    fireEvent.click(target, { detail: 0 });

    expect(onClick).toHaveBeenCalledTimes(1);
  });

  test("leaves a press on a nested control to that control", () => {
    const { onLongPress } = setup();

    pointer("pointerdown", screen.getByRole("button", { name: "inner" }));
    vi.advanceTimersByTime(LONG_PRESS_MS);

    expect(onLongPress).not.toHaveBeenCalled();
  });
});
