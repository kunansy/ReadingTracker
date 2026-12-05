import { useCallback, useEffect, useRef } from "react";
import type { MouseEvent, PointerEvent } from "react";

import type { Point } from "../lib/clampToViewport";

export const LONG_PRESS_MS = 500;
export const MOVE_TOLERANCE_PX = 10;

const OWN_PRESS_BEHAVIOUR = "a, button, input, textarea, select, summary, label";

export interface LongPressHandlers {
  onPointerDown: (e: PointerEvent) => void;
  onPointerMove: (e: PointerEvent) => void;
  onPointerUp: () => void;
  onPointerCancel: () => void;
  onClickCapture: (e: MouseEvent) => void;
}

interface PressState {
  timer: ReturnType<typeof setTimeout> | null;
  start: Point;
  hasFired: boolean;
}

export function useLongPress(): (onLongPress: (point: Point) => void) => LongPressHandlers {
  const state = useRef<PressState>({ timer: null, start: { x: 0, y: 0 }, hasFired: false });

  const cancel = useCallback(() => {
    if (state.current.timer !== null) {
      clearTimeout(state.current.timer);
      state.current.timer = null;
    }
  }, []);

  useEffect(() => cancel, [cancel]);

  return useCallback(
    (onLongPress) => ({
      onPointerDown: (e) => {
        cancel();
        state.current.hasFired = false;
        const isOnControl = e.target instanceof Element && e.target.closest(OWN_PRESS_BEHAVIOUR);
        if (e.pointerType !== "touch" || isOnControl) {
          return;
        }
        const start = { x: e.clientX, y: e.clientY };
        state.current.start = start;
        state.current.timer = setTimeout(() => {
          state.current.timer = null;
          state.current.hasFired = true;
          onLongPress(start);
        }, LONG_PRESS_MS);
      },
      onPointerMove: (e) => {
        const { start } = state.current;
        const distance = Math.hypot(e.clientX - start.x, e.clientY - start.y);
        if (distance > MOVE_TOLERANCE_PX) {
          cancel();
        }
      },
      onPointerUp: cancel,
      onPointerCancel: cancel,
      // The click that ends a long press must not also activate the item under the finger.
      // A keyboard click (detail 0) has no pointerdown to reset the flag, so it is let through.
      onClickCapture: (e) => {
        const wasLongPress = state.current.hasFired;
        state.current.hasFired = false;
        if (wasLongPress && e.detail > 0) {
          e.preventDefault();
          e.stopPropagation();
        }
      },
    }),
    [cancel],
  );
}
