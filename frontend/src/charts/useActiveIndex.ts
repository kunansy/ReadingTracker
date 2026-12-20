import { useCallback, useState, type KeyboardEvent, type PointerEvent } from "react";

interface ActiveIndex {
  active: number | null;
  setActive: (index: number | null) => void;
  /** Arrow keys walk the marks, Home and End jump to the borders, Escape leaves. */
  onKeyDown: (event: KeyboardEvent) => void;
  onFocus: () => void;
  onBlur: () => void;
  /** The mark a slider over the marks stands on: the active one, the last one otherwise. */
  cursor: number;
}

/**
 * A finger leaves the chart the moment it is lifted: the mark it tapped stays active,
 * until the chart loses the focus.
 */
export function leaveUnlessTouch(
  event: PointerEvent,
  setActive: (index: number | null) => void,
): void {
  if (event.pointerType !== "touch") {
    setActive(null);
  }
}

/** The mark of a chart the pointer or the keyboard is on. */
export function useActiveIndex(count: number): ActiveIndex {
  const [active, setActive] = useState<number | null>(null);
  const last = count - 1;

  const onKeyDown = useCallback(
    (event: KeyboardEvent) => {
      const moves: Record<string, (current: number) => number> = {
        ArrowLeft: (current) => Math.max(0, current - 1),
        ArrowRight: (current) => Math.min(last, current + 1),
        Home: () => 0,
        End: () => last,
      };
      const move = moves[event.key];
      if (move && count > 0) {
        event.preventDefault();
        setActive((current) => move(current ?? last));
      } else if (event.key === "Escape") {
        setActive(null);
      }
    },
    [count, last],
  );

  const onFocus = useCallback(() => {
    setActive((current) => current ?? (count > 0 ? last : null));
  }, [count, last]);
  const onBlur = useCallback(() => setActive(null), []);

  const current = active !== null && active <= last ? active : null;
  return {
    active: current,
    setActive,
    onKeyDown,
    onFocus,
    onBlur,
    cursor: current ?? Math.max(last, 0),
  };
}
