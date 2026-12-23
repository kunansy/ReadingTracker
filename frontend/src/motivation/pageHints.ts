import type { GetOverviewResponse } from "../api/schema";
import { formatNumber, plural } from "../charts/format";

/** `unit` is the plural name of what the material counts: "pages", "lectures". */
export function amountOf(amount: number, unit: string): string {
  if (amount === 1) {
    return `1 ${unit.replace(/s$/, "")}`;
  }
  return `${formatNumber(amount)} ${unit}`;
}

/** How far the end of a material being read is: only the amount when the days are unknown, nothing once it is reached. */
export function readingHint(
  remainingPages: number | null | undefined,
  remainingDays: number | null | undefined,
  unit: string,
): string | null {
  if (remainingPages == null || remainingPages <= 0) {
    return null;
  }
  const left = `${amountOf(remainingPages, unit)} left`;
  if (remainingDays == null) {
    return `${left}.`;
  }
  if (remainingDays <= 1) {
    return `${left}: one sitting at your pace.`;
  }
  return `${left}: ${formatNumber(remainingDays)} days at your pace.`;
}

export function repeatHeadline(repeatDue: number): string | null {
  if (repeatDue <= 0) {
    return null;
  }
  if (repeatDue === 1) {
    return "1 material has waited over a month. Repeat it before it fades.";
  }
  return `${formatNumber(repeatDue)} materials have waited over a month. Start with the first one.`;
}

export function outlineNudge(notesCount: number, isOutlined: boolean): string | null {
  if (isOutlined || notesCount <= 0) {
    return null;
  }
  return `${plural(notesCount, "note")} written: the outline is one step away.`;
}

/** What a note saved now changes; nothing once the day already has one. */
export function noteHint(overview: GetOverviewResponse): string | null {
  if (overview.notes_today > 0) {
    return null;
  }
  const streak = overview.notes_streak.current;
  if (streak > 0) {
    return `This note extends your notes streak to ${formatNumber(streak + 1)} days.`;
  }
  return "This note starts a new notes streak.";
}

/** What a reading log saved now changes: the way left to the goal of the day. */
export function logHint(overview: GetOverviewResponse): string | null {
  const goal = overview.pages_goal;
  if (goal <= 0) {
    return null;
  }
  const left = goal - overview.pages_today;
  if (left <= 0) {
    return `Today's goal is done: ${formatNumber(overview.pages_today)} of ${formatNumber(goal)} pages. The rest is a bonus.`;
  }
  if (overview.pages_today === 0 && overview.reading_streak.current > 0) {
    return `${plural(left, "page")} to today's goal. Any log keeps the ${formatNumber(overview.reading_streak.current)}-day reading streak.`;
  }
  return `${plural(left, "page")} to today's goal of ${formatNumber(goal)}.`;
}
