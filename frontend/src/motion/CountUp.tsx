import { useEffect, useRef, useState } from "react";

import { formatNumber } from "../charts/format";
import { browserPrefersReducedMotion } from "./reducedMotion";

export const COUNT_UP_DURATION_MS = 600;
const EASE_OUT_POWER = 3;

export interface CountUpEnvironment {
  now: () => number;
  requestFrame: (step: () => void) => number;
  cancelFrame: (handle: number) => void;
  prefersReducedMotion: () => boolean;
}

const browserEnvironment: CountUpEnvironment = {
  now: () => performance.now(),
  requestFrame: (step) => window.requestAnimationFrame(step),
  cancelFrame: (handle) => window.cancelAnimationFrame(handle),
  prefersReducedMotion: browserPrefersReducedMotion,
};

interface CountUpProps {
  value: number;
  className?: string;
  durationMs?: number;
  env?: CountUpEnvironment;
}

function easeOut(progress: number): number {
  return 1 - (1 - progress) ** EASE_OUT_POWER;
}

function valueAt(from: number, to: number, progress: number): number {
  if (progress >= 1) {
    return to;
  }
  const between = from + (to - from) * easeOut(progress);
  return Number.isInteger(from) && Number.isInteger(to) ? Math.round(between) : between;
}

/** Counts from the number shown before to a new `value`; the first render shows it at once. */
export function CountUp({
  value,
  className,
  durationMs = COUNT_UP_DURATION_MS,
  env = browserEnvironment,
}: CountUpProps) {
  const [count, setCount] = useState({ target: value, shown: value });
  const shownRef = useRef(value);

  if (count.target !== value) {
    setCount({ target: value, shown: env.prefersReducedMotion() ? value : count.shown });
  }

  useEffect(() => {
    const from = shownRef.current;
    if (from === value) {
      return;
    }
    if (env.prefersReducedMotion()) {
      shownRef.current = value;
      return;
    }

    const startedAt = env.now();
    let handle = env.requestFrame(function step() {
      const progress = Math.min((env.now() - startedAt) / durationMs, 1);
      const shown = valueAt(from, value, progress);
      shownRef.current = shown;
      setCount({ target: value, shown });
      if (progress < 1) {
        handle = env.requestFrame(step);
      }
    });
    return () => env.cancelFrame(handle);
  }, [value, durationMs, env]);

  return (
    <span className={className}>
      <span className="visually-hidden">{formatNumber(value)}</span>
      <span aria-hidden="true">{formatNumber(count.shown)}</span>
    </span>
  );
}
