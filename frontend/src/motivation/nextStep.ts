import type {
  AchievementKind,
  GetAchievementsResponse,
  GetOverviewResponse,
  LadderItem,
  Streak,
} from "../api/schema";
import { formatNumber, plural } from "../charts/format";
import { achievementLabel } from "./achievementLabels";
import { isSameMonth } from "./isoDate";

export type HintTone = "risk" | "goal" | "compare" | "repeat" | "start";

export interface Hint {
  text: string;
  /** Where the step is done; `null` when the hint only reports. */
  to: string | null;
  tone: HintTone;
}

export const EVENING_HOUR = 18;
const RECORD_DAYS_AWAY = 2;
const BEST_MONTH_NOTES_AWAY = 5;
/** Without a goal yet, a material this close to its end is worth finishing today. */
const CLOSE_PAGES_WITHOUT_GOAL = 30;
const MILESTONE_GOAL_DAYS = 2;

const ADD_LOG = "/reading_logs/add";
const ADD_NOTE = "/notes/add";
const REPEAT = "/materials/repeat";

/** How close the total of a kind has to be to its next threshold to be worth a hint. */
function milestoneReach(overview: GetOverviewResponse): Partial<Record<AchievementKind, number>> {
  return {
    notes_total: 3,
    materials_completed: 2,
    repeats_total: 2,
    outlines_total: 1,
    pages_total: overview.pages_goal * MILESTONE_GOAL_DAYS,
  };
}

const MILESTONE_LINKS: Partial<Record<AchievementKind, string>> = {
  notes_total: ADD_NOTE,
  materials_completed: "/materials/reading",
  repeats_total: REPEAT,
  outlines_total: "/materials/completed",
  pages_total: ADD_LOG,
};

const MILESTONE_UNITS: Partial<Record<AchievementKind, string>> = {
  notes_total: "note",
  materials_completed: "material",
  repeats_total: "repeat",
  outlines_total: "outline",
  pages_total: "page",
};

interface StreakAtRisk {
  streak: Streak;
  name: string;
  save: string;
  to: string;
}

function streakAtRisk(overview: GetOverviewResponse): Hint | null {
  const streaks: StreakAtRisk[] = [
    {
      streak: overview.reading_streak,
      name: "Reading",
      save: "a few pages today keep it",
      to: ADD_LOG,
    },
    { streak: overview.notes_streak, name: "Notes", save: "one note today keeps it", to: ADD_NOTE },
    {
      streak: overview.repeat_streak,
      name: "Repeat",
      save: "one repeat today keeps it",
      to: REPEAT,
    },
  ];
  const doneToday = [overview.pages_today, overview.notes_today, overview.repeats_today];
  const atRisk = streaks.filter((item, index) => item.streak.current > 0 && doneToday[index] === 0);
  if (atRisk.length === 0) {
    return null;
  }

  const longest = atRisk.reduce((top, item) =>
    item.streak.current > top.streak.current ? item : top,
  );
  return {
    text: `${longest.name} streak of ${plural(longest.streak.current, "day")} is at risk: ${longest.save}.`,
    to: longest.to,
    tone: "risk",
  };
}

function closeMaterial(overview: GetOverviewResponse): Hint | null {
  const material = overview.closest_material;
  if (!material) {
    return null;
  }
  const reach = overview.pages_goal || CLOSE_PAGES_WITHOUT_GOAL;
  if (material.remaining_pages > reach) {
    return null;
  }
  return {
    text: `${plural(material.remaining_pages, "page")} left in «${material.title}»: finish it today.`,
    to: `${ADD_LOG}?material_id=${material.material_id}`,
    tone: "goal",
  };
}

function goalInReach(overview: GetOverviewResponse): Hint | null {
  const left = overview.pages_goal - overview.pages_today;
  if (overview.pages_today === 0 || left <= 0) {
    return null;
  }
  return {
    text: `${plural(left, "more page")} to today's goal of ${formatNumber(overview.pages_goal)}.`,
    to: ADD_LOG,
    tone: "goal",
  };
}

function closeMilestone(
  overview: GetOverviewResponse,
  achievements: GetAchievementsResponse | undefined,
): Hint | null {
  if (!achievements) {
    return null;
  }
  const reach = milestoneReach(overview);
  for (const ladder of achievements.ladders) {
    const limit = reach[ladder.kind];
    const unit = MILESTONE_UNITS[ladder.kind];
    const left = ladder.next_threshold - ladder.value;
    if (limit === undefined || unit === undefined || left <= 0 || left > limit) {
      continue;
    }
    return {
      text: `${plural(left, `more ${unit}`)} to the milestone: ${achievementLabel(ladder.kind, ladder.next_threshold)}.`,
      to: MILESTONE_LINKS[ladder.kind] ?? null,
      tone: "goal",
    };
  }
  return null;
}

function closeRecord(overview: GetOverviewResponse): Hint | null {
  const streaks = [
    {
      streak: overview.reading_streak,
      isDoneToday: overview.pages_today > 0,
      name: "reading",
      to: ADD_LOG,
    },
    {
      streak: overview.notes_streak,
      isDoneToday: overview.notes_today > 0,
      name: "notes",
      to: ADD_NOTE,
    },
    {
      streak: overview.repeat_streak,
      isDoneToday: overview.repeats_today > 0,
      name: "repeat",
      to: REPEAT,
    },
  ];
  for (const { streak, isDoneToday, name, to } of streaks) {
    // A run that is the longest one already has nothing left to do today.
    if (isDoneToday && streak.current >= streak.longest) {
      continue;
    }
    const away = streak.longest - streak.current + 1;
    if (streak.current > 0 && away >= 1 && away <= RECORD_DAYS_AWAY) {
      return {
        text: `${plural(away, "more day")} to beat your longest ${name} streak of ${plural(streak.longest, "day")}.`,
        to,
        tone: "compare",
      };
    }
  }
  return null;
}

function closeBestMonth(overview: GetOverviewResponse): Hint | null {
  const best = overview.best_notes_month;
  // The best month counts this one too: once it leads, there is nothing left to beat.
  if (!best || isSameMonth(best.month, overview.today)) {
    return null;
  }
  const away = best.amount - overview.notes_this_month + 1;
  if (away < 1 || away > BEST_MONTH_NOTES_AWAY) {
    return null;
  }
  return {
    text: `${plural(away, "more note")} to make this your best month for notes.`,
    to: ADD_NOTE,
    tone: "compare",
  };
}

function betterWeek(overview: GetOverviewResponse): Hint | null {
  const { pages_last_7_days: last, pages_previous_7_days: previous } = overview;
  if (previous === 0 || last <= previous) {
    return null;
  }
  const percent = Math.round(((last - previous) / previous) * 100);
  return {
    text: `${formatNumber(percent)}% more pages than the week before: keep the pace.`,
    to: null,
    tone: "compare",
  };
}

function repeatDue(overview: GetOverviewResponse): Hint | null {
  if (overview.repeat_due === 0) {
    return null;
  }
  const verb = overview.repeat_due === 1 ? "waits" : "wait";
  return {
    text: `${plural(overview.repeat_due, "material")} ${verb} for a repeat for over a month.`,
    to: REPEAT,
    tone: "repeat",
  };
}

const TOTAL_KINDS: ReadonlySet<AchievementKind> = new Set([
  "pages_total",
  "materials_completed",
  "notes_total",
  "repeats_total",
  "outlines_total",
]);

export interface Milestone {
  label: string;
  left: number;
}

function ladderProgress(ladder: LadderItem): number {
  const from = ladder.last_threshold ?? 0;
  const span = ladder.next_threshold - from;
  if (span <= 0) {
    return 0;
  }
  return (ladder.value - from) / span;
}

/** The cumulative milestone the reader is closest to, by the share of the way already made. */
export function nearestMilestone(achievements: GetAchievementsResponse): Milestone | null {
  let nearest: LadderItem | null = null;
  for (const ladder of achievements.ladders) {
    if (!TOTAL_KINDS.has(ladder.kind) || ladder.next_threshold <= ladder.value) {
      continue;
    }
    if (nearest === null || ladderProgress(ladder) > ladderProgress(nearest)) {
      nearest = ladder;
    }
  }
  if (nearest === null) {
    return null;
  }
  return {
    label: achievementLabel(nearest.kind, nearest.next_threshold),
    left: nearest.next_threshold - nearest.value,
  };
}

/** How one more note today changes the notes streak. */
export function notesStep(overview: GetOverviewResponse): string {
  const { current } = overview.notes_streak;
  if (overview.notes_today > 0) {
    return `${plural(overview.notes_today, "note")} today: the streak stands at ${plural(current, "day")}.`;
  }
  if (current > 0) {
    return `One note today makes it ${plural(current + 1, "day")} in a row.`;
  }
  return "One note today starts a new streak.";
}

/**
 * The one step worth taking now. `hour` is the local hour of the reader: a streak with
 * nothing done today is at risk only in the evening.
 */
export function nextStep(
  overview: GetOverviewResponse,
  achievements: GetAchievementsResponse | undefined,
  hour: number,
): Hint {
  const candidates: (() => Hint | null)[] = [
    () => (hour >= EVENING_HOUR ? streakAtRisk(overview) : null),
    () => closeMaterial(overview),
    () => goalInReach(overview),
    () => closeMilestone(overview, achievements),
    () => closeRecord(overview),
    () => closeBestMonth(overview),
    () => betterWeek(overview),
    () => repeatDue(overview),
  ];
  for (const candidate of candidates) {
    const hint = candidate();
    if (hint) {
      return hint;
    }
  }
  return { text: notesStep(overview), to: ADD_NOTE, tone: "start" };
}
