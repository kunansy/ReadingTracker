import type { GetOverviewResponse, Streak } from "../api/schema";
import { formatNumber, plural } from "../charts/format";
import { isSameMonth } from "./isoDate";

export type Action =
  | "note"
  | "note-update"
  | "log"
  | "complete"
  | "complete-to-outline"
  | "repeat"
  | "start"
  | "card"
  | "material"
  | "outline";

export interface Effect {
  message: string;
  detail: string | null;
  /** A big effect is celebrated in the calm tone too. */
  isBig: boolean;
}

function hasGrown(before: Streak | undefined, after: Streak): boolean {
  return before !== undefined && after.current > before.current;
}

function isRecord(before: Streak | undefined, after: Streak): boolean {
  return before !== undefined && after.current > before.longest;
}

function streakDetail(name: string, streak: Streak): string {
  return `${name} streak: ${plural(streak.current, "day")}.`;
}

/** Whether the notes of this month have just passed the best of the months before it. */
function hasBeatenBestMonth(before: GetOverviewResponse, after: GetOverviewResponse): boolean {
  const best = before.best_notes_month;
  if (!best) {
    return false;
  }
  return (
    !isSameMonth(best.month, before.today) &&
    before.notes_this_month <= best.amount &&
    after.notes_this_month > best.amount
  );
}

function noteEffect(before: GetOverviewResponse | undefined, after: GetOverviewResponse): Effect {
  const message = "Note saved.";
  if (hasGrown(before?.notes_streak, after.notes_streak)) {
    return {
      message,
      detail: streakDetail("Notes", after.notes_streak),
      isBig: isRecord(before?.notes_streak, after.notes_streak),
    };
  }
  if (before && hasBeatenBestMonth(before, after)) {
    return { message, detail: "This is now your best month for notes.", isBig: true };
  }
  return { message, detail: `${plural(after.notes_today, "note")} today.`, isBig: false };
}

function logEffect(before: GetOverviewResponse | undefined, after: GetOverviewResponse): Effect {
  const added = after.pages_today - (before?.pages_today ?? after.pages_today);
  const message = added > 0 ? `+${plural(added, "page")}.` : "Reading logged.";
  const goal = after.pages_goal;
  if (before && goal > 0 && before.pages_today < goal && after.pages_today >= goal) {
    return { message, detail: "Daily goal reached.", isBig: true };
  }
  if (hasGrown(before?.reading_streak, after.reading_streak)) {
    return {
      message,
      detail: streakDetail("Reading", after.reading_streak),
      isBig: isRecord(before?.reading_streak, after.reading_streak),
    };
  }
  if (goal > 0 && after.pages_today < goal) {
    return {
      message,
      detail: `Daily goal: ${formatNumber(after.pages_today)} of ${plural(goal, "page")}.`,
      isBig: false,
    };
  }
  return { message, detail: null, isBig: false };
}

function repeatEffect(before: GetOverviewResponse | undefined, after: GetOverviewResponse): Effect {
  const message = "Repeat counted.";
  if (hasGrown(before?.repeat_streak, after.repeat_streak)) {
    return {
      message,
      detail: streakDetail("Repeat", after.repeat_streak),
      isBig: isRecord(before?.repeat_streak, after.repeat_streak),
    };
  }
  if (after.repeat_due === 0) {
    return { message, detail: "The repeat queue is clear.", isBig: true };
  }
  return {
    message,
    detail: `${plural(after.repeat_due, "material")} left to repeat.`,
    isBig: false,
  };
}

const PLAIN_EFFECTS: Readonly<Record<Exclude<Action, "note" | "log" | "repeat">, Effect>> = {
  "note-update": { message: "Note updated.", detail: null, isBig: false },
  complete: { message: "Material completed.", detail: null, isBig: true },
  "complete-to-outline": {
    message: "Material completed.",
    detail: "Its notes are one step away from an outline.",
    isBig: true,
  },
  start: { message: "Material started.", detail: "Log the first pages today.", isBig: false },
  card: { message: "Card added.", detail: null, isBig: false },
  material: { message: "Material added to the queue.", detail: null, isBig: false },
  outline: { message: "Outline done.", detail: "The material is ready to repeat.", isBig: true },
};

const ACTION_MESSAGES: Readonly<Record<Action, string>> = {
  note: "Note saved.",
  log: "Reading logged.",
  repeat: "Repeat counted.",
  "note-update": PLAIN_EFFECTS["note-update"].message,
  complete: PLAIN_EFFECTS.complete.message,
  "complete-to-outline": PLAIN_EFFECTS["complete-to-outline"].message,
  start: PLAIN_EFFECTS.start.message,
  card: PLAIN_EFFECTS.card.message,
  material: PLAIN_EFFECTS.material.message,
  outline: PLAIN_EFFECTS.outline.message,
};

/** An outline is a step ahead only when there are notes to write it from. */
export function completeAction(notesCount: number, isOutlined: boolean): Action {
  return notesCount > 0 && !isOutlined ? "complete-to-outline" : "complete";
}

/** The effect to report when the overview after the action could not be read. */
export function plainEffect(action: Action): Effect {
  return { message: ACTION_MESSAGES[action], detail: null, isBig: false };
}

/** An overview read in a day before `after` holds the counters of that day, not of today. */
function atDayOf(
  before: GetOverviewResponse | undefined,
  after: GetOverviewResponse,
): GetOverviewResponse | undefined {
  if (!before || before.today === after.today) {
    return before;
  }
  return { ...before, pages_today: 0, notes_today: 0, repeats_today: 0 };
}

/**
 * What an action has changed, from the overview before and after it. `before` is missing
 * when the overview was not loaded yet: the effect then reports only the state after.
 */
export function describeEffect(
  action: Action,
  before: GetOverviewResponse | undefined,
  after: GetOverviewResponse,
): Effect {
  const sameDayBefore = atDayOf(before, after);
  switch (action) {
    case "note":
      return noteEffect(sameDayBefore, after);
    case "log":
      return logEffect(sameDayBefore, after);
    case "repeat":
      return repeatEffect(sameDayBefore, after);
    default:
      return PLAIN_EFFECTS[action];
  }
}
