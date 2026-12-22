import type { GetAchievementsResponse, GetOverviewResponse, LadderItem } from "../api/schema";

/** A quiet day: nothing done, no streaks, nothing close. */
export const QUIET_OVERVIEW: GetOverviewResponse = {
  today: "2026-12-19",
  pages_today: 0,
  notes_today: 0,
  reading_streak: { current: 0, longest: 0 },
  notes_streak: { current: 0, longest: 0 },
  pages_this_month: 0,
  projected_pages: 0,
  notes_this_month: 0,
  best_notes_month: null,
  outline_ready: 0,
  total_pages: 0,
  total_notes: 0,
  active_days: 0,
  pages_goal: 40,
  notes_goal: 1,
  repeat_streak: { current: 0, longest: 0 },
  repeats_today: 0,
  repeat_due: 0,
  pages_last_7_days: 0,
  pages_previous_7_days: 0,
  notes_last_7_days: 0,
  notes_previous_7_days: 0,
  best_pages_month: null,
  closest_material: null,
};

export function overview(fields: Partial<GetOverviewResponse> = {}): GetOverviewResponse {
  return { ...QUIET_OVERVIEW, ...fields };
}

export function ladder(fields: Partial<LadderItem> & Pick<LadderItem, "kind">): LadderItem {
  return {
    value: 0,
    level: 0,
    last_threshold: null,
    last_earned_at: null,
    next_threshold: 1,
    ...fields,
  };
}

export function achievements(
  fields: Partial<GetAchievementsResponse> = {},
): GetAchievementsResponse {
  return { ladders: [], periods: [], unseen: [], ...fields };
}
