import type { TrendDay } from "../../../api/schema";
import type { Bar } from "../../../charts/BarChart";
import { formatDay, formatFullDay, formatMonth, formatShortMonth } from "../../../charts/format";

const DAILY_UP_TO = 45;
const WEEKLY_UP_TO = 400;
const WEEK = 7;

export type Granularity = "day" | "week" | "month";

export interface Buckets {
  granularity: Granularity;
  bars: Bar[];
}

function sum(days: readonly TrendDay[]): number {
  return days.reduce((total, day) => total + day.amount, 0);
}

function hasCompletion(days: readonly TrendDay[]): boolean {
  return days.some((day) => day.has_completion);
}

function weekly(days: readonly TrendDay[]): Bar[] {
  // Chunks are counted from the last day, so the newest week is always a whole one.
  const offset = days.length % WEEK;
  const chunks = offset ? [days.slice(0, offset)] : [];
  for (let start = offset; start < days.length; start += WEEK) {
    chunks.push(days.slice(start, start + WEEK));
  }
  return chunks.map((chunk) => {
    const first = chunk[0]?.date ?? "";
    const last = chunk.at(-1)?.date ?? first;
    return {
      key: first,
      label: formatDay(first),
      title: first === last ? formatFullDay(first) : `${formatDay(first)} – ${formatFullDay(last)}`,
      value: sum(chunk),
      isHighlighted: hasCompletion(chunk),
    };
  });
}

function monthly(days: readonly TrendDay[]): Bar[] {
  const months = new Map<string, TrendDay[]>();
  for (const day of days) {
    const month = day.date.slice(0, 7);
    const chunk = months.get(month);
    if (chunk) chunk.push(day);
    else months.set(month, [day]);
  }
  return [...months.entries()].map(([month, chunk]) => ({
    key: month,
    label: formatShortMonth(`${month}-01`),
    title: formatMonth(`${month}-01`),
    value: sum(chunk),
    isHighlighted: hasCompletion(chunk),
  }));
}

/** Bars a chart can hold: days of a short span, weeks or months of a long one. */
export function bucketDays(days: readonly TrendDay[]): Buckets {
  if (days.length <= DAILY_UP_TO) {
    return {
      granularity: "day",
      bars: days.map((day) => ({
        key: day.date,
        label: formatDay(day.date),
        title: formatFullDay(day.date),
        value: day.amount,
        isHighlighted: day.has_completion,
      })),
    };
  }
  if (days.length <= WEEKLY_UP_TO) {
    return { granularity: "week", bars: weekly(days) };
  }
  return { granularity: "month", bars: monthly(days) };
}
