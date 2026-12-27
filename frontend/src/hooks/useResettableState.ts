import { useState, type Dispatch, type SetStateAction } from "react";

/**
 * A state that goes back to `initial` when `resetKey` changes. The reset happens during the render,
 * so the stale value never reaches the screen.
 */
export function useResettableState<T>(
  initial: T,
  resetKey: unknown = initial,
): [T, Dispatch<SetStateAction<T>>] {
  const [state, setState] = useState<T>(() => initial);
  const [seenKey, setSeenKey] = useState(() => resetKey);

  if (!Object.is(seenKey, resetKey)) {
    setSeenKey(() => resetKey);
    setState(() => initial);
  }

  return [state, setState];
}
