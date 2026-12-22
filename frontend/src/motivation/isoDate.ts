const ISO_MONTH_LENGTH = "2026-12".length;

/** Whether two ISO dates are in the same month of the same year. */
export function isSameMonth(first: string, second: string): boolean {
  return first.slice(0, ISO_MONTH_LENGTH) === second.slice(0, ISO_MONTH_LENGTH);
}
