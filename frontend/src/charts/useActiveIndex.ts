import { useCallback, useState, type KeyboardEvent, type PointerEvent } from "react";

type ArrowKey = "ArrowLeft" | "ArrowRight" | "ArrowUp" | "ArrowDown";

/** How many marks every arrow walks; a negative step walks back. */
export type ArrowSteps = Readonly<Record<ArrowKey, number>>;

/** A row of marks: up and down walk like right and left. */
const ROW_STEPS: ArrowSteps = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: 1, ArrowDown: -1 };

interface ActiveIndex {
  active: number | null;
  /** An index outside the marks becomes the nearest one; a chart without marks has none. */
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

function isArrow(key: string): key is ArrowKey {
  return Object.hasOwn(ROW_STEPS, key);
}

function clamp(index: number, last: number): number {
  return Math.min(last, Math.max(0, index));
}

/** The mark of a chart the pointer or the keyboard is on. */
export function useActiveIndex(count: number, steps: ArrowSteps = ROW_STEPS): ActiveIndex {
  const [stored, setStored] = useState<number | null>(null);
  const last = count - 1;

  const setActive = useCallback(
    (index: number | null) => {
      setStored(index === null || count === 0 ? null : clamp(index, last));
    },
    [count, last],
  );

  const onKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setStored(null);
        return;
      }
      // Alt+Left is the Back of the browser.
      if (count === 0 || event.metaKey || event.altKey || event.ctrlKey) {
        return;
      }
      const move = (current: number): number | undefined => {
        if (isArrow(event.key)) return current + steps[event.key];
        if (event.key === "Home") return 0;
        if (event.key === "End") return last;
        return undefined;
      };
      if (move(last) === undefined) {
        return;
      }
      event.preventDefault();
      setStored((current) => clamp(move(clamp(current ?? last, last)) ?? last, last));
    },
    [count, last, steps],
  );

  const onFocus = useCallback(() => {
    setStored((current) => current ?? (count > 0 ? last : null));
  }, [count, last]);
  const onBlur = useCallback(() => setStored(null), []);

  const active = stored !== null && stored <= last ? stored : null;
  return { active, setActive, onKeyDown, onFocus, onBlur, cursor: active ?? Math.max(last, 0) };
}
