/** The share of `max` that `value` fills, from 0 to 1; 0 when either is not a usable number. */
export function progressRatio(value: number, max: number): number {
  if (max <= 0 || Number.isNaN(value) || Number.isNaN(max)) {
    return 0;
  }
  return Math.min(Math.max(value / max, 0), 1);
}
