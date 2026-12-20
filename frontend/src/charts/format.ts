const LOCALE = "en-US";
const COMPACT_FROM = 10_000;
const PERCENT = 100;

const dayFormat = new Intl.DateTimeFormat(LOCALE, {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});
const fullDayFormat = new Intl.DateTimeFormat(LOCALE, {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
const monthFormat = new Intl.DateTimeFormat(LOCALE, {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const shortMonthFormat = new Intl.DateTimeFormat(LOCALE, { month: "short", timeZone: "UTC" });
const numberFormat = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2 });
const compactFormat = new Intl.NumberFormat(LOCALE, {
  notation: "compact",
  maximumFractionDigits: 1,
});

/** An ISO date (`2026-12-19`) as a UTC instant, so the day never shifts with the time zone. */
export function parseDay(isoDate: string): Date {
  return new Date(`${isoDate.slice(0, 10)}T00:00:00Z`);
}

export function toIsoDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}

function isValid(date: Date): boolean {
  return !Number.isNaN(date.getTime());
}

/** A date that cannot be read stays as it came: formatting it would throw and take the chart down. */
function formatDate(format: Intl.DateTimeFormat, isoDate: string): string {
  const date = parseDay(isoDate);
  return isValid(date) ? format.format(date) : isoDate;
}

export function addDays(isoDate: string, days: number): string {
  const date = parseDay(isoDate);
  date.setUTCDate(date.getUTCDate() + days);
  return isValid(date) ? toIsoDay(date) : isoDate;
}

export function formatDay(isoDate: string): string {
  return formatDate(dayFormat, isoDate);
}

export function formatFullDay(isoDate: string): string {
  return formatDate(fullDayFormat, isoDate);
}

export function formatMonth(isoDate: string): string {
  return formatDate(monthFormat, isoDate);
}

export function formatShortMonth(isoDate: string): string {
  return formatDate(shortMonthFormat, isoDate);
}

export function formatNumber(value: number): string {
  return numberFormat.format(value);
}

/** Axis ticks: in full under 10,000, compact (`12K`) from there. */
export function formatTick(value: number): string {
  return value >= COMPACT_FROM ? compactFormat.format(value) : numberFormat.format(value);
}

/**
 * A share in whole percent that does not round its way to a border:
 * 100 only when nothing is left, 0 only when nothing is done.
 */
export function wholePercent(part: number, total: number): number {
  if (total <= 0 || part <= 0) {
    return 0;
  }
  if (part >= total) {
    return PERCENT;
  }
  return Math.min(PERCENT - 1, Math.max(1, Math.floor((part / total) * PERCENT)));
}

export function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${formatNumber(count)} ${count === 1 ? singular : pluralForm}`;
}
