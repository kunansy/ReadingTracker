const NICE_STEPS = [1, 2, 5, 10] as const;
const DEFAULT_TICK_COUNT = 4;

export interface Scale {
  /** Position of a value inside `[0, length]`, 0 being the domain start. */
  toPosition: (value: number) => number;
  ticks: number[];
}

/** Round ticks from 0 up to the first one that is not below `max`. */
export function niceTicks(max: number, count: number = DEFAULT_TICK_COUNT): number[] {
  if (!Number.isFinite(max) || max <= 0) {
    return [0, 1];
  }
  const rawStep = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const factor = NICE_STEPS.find((step) => step * magnitude >= rawStep) ?? 10;
  const step = Math.max(factor * magnitude, 1);

  const steps = Math.ceil(max / step);
  return Array.from({ length: steps + 1 }, (_, index) => index * step);
}

export function linearScale(max: number, length: number): Scale {
  const ticks = niceTicks(max);
  const top = ticks.at(-1) ?? 1;
  return { ticks, toPosition: (value) => (value / top) * length };
}

/** A scale of powers of ten covering `[min, max]`; values below 1 sit at the start. */
export function logScale(min: number, max: number, length: number): Scale {
  const low = Math.floor(Math.log10(Math.max(min, 1)));
  const high = Math.max(Math.ceil(Math.log10(Math.max(max, 1))), low + 1);
  const ticks = Array.from({ length: high - low + 1 }, (_, index) => 10 ** (low + index));

  return {
    ticks,
    toPosition: (value) => ((Math.log10(Math.max(value, 10 ** low)) - low) / (high - low)) * length,
  };
}

/** Every how many labels to keep so that at most `maxLabels` of `count` are drawn. */
export function labelStep(count: number, maxLabels: number): number {
  return Math.max(1, Math.ceil(count / Math.max(1, maxLabels)));
}
