import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError, unwrap } from "../api/client";
import { ACHIEVEMENTS_SEEN_MAX_ITEMS } from "../api/constraints";
import type { GetAchievementsResponse } from "../api/schema";
import { keepsOverview } from "../system/queries";

const STALE_TIME_MS = 60_000;
const CONFLICT = 409;

export const achievementKeys = {
  all: ["achievements"],
} as const;

function achievementsOptions() {
  return queryOptions({
    queryKey: achievementKeys.all,
    queryFn: () => unwrap(api.GET("/api/v1/system/achievements")),
    staleTime: STALE_TIME_MS,
  });
}

export function useAchievements() {
  return useQuery(achievementsOptions());
}

/** Stores what the activity has earned by now; the answer replaces the cached achievements. */
export function useAwardAchievements() {
  const queryClient = useQueryClient();
  return useMutation({
    meta: keepsOverview,
    mutationFn: () => unwrap(api.POST("/api/v1/system/achievements/award")),
    onSuccess: async (achievements) => {
      // A read that began before the award would put the older list back.
      await queryClient.cancelQueries({ queryKey: achievementKeys.all });
      queryClient.setQueryData<GetAchievementsResponse>(achievementKeys.all, achievements);
    },
  });
}

function postSeen(achievementIds: string[]) {
  return unwrap(
    api.POST("/api/v1/system/achievements/seen", {
      body: { achievement_ids: achievementIds },
    }),
  );
}

function seenBatches(achievementIds: readonly string[]): string[][] {
  const count = Math.ceil(achievementIds.length / ACHIEVEMENTS_SEEN_MAX_ITEMS);
  return Array.from({ length: count }, (_, index) =>
    achievementIds.slice(
      index * ACHIEVEMENTS_SEEN_MAX_ITEMS,
      (index + 1) * ACHIEVEMENTS_SEEN_MAX_ITEMS,
    ),
  );
}

export function useMarkAchievementsSeen() {
  const queryClient = useQueryClient();

  const markBatch = async (achievementIds: string[]) => {
    try {
      await postSeen(achievementIds);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === CONFLICT)) {
        throw error;
      }
      // One id seen elsewhere rejects the whole batch: the ones still unseen are sent again.
      const fresh = await queryClient.query({ ...achievementsOptions(), staleTime: 0 });
      const unseen = new Set(fresh.unseen.map((item) => item.achievement_id));
      const left = achievementIds.filter((id) => unseen.has(id));
      if (left.length > 0) {
        await postSeen(left);
      }
    }
  };

  return useMutation({
    meta: keepsOverview,
    mutationFn: async (achievementIds: string[]) => {
      for (const batch of seenBatches(achievementIds)) {
        await markBatch(batch);
      }
    },
    onError: () => {
      void queryClient.invalidateQueries({ queryKey: achievementKeys.all });
    },
    onSuccess: (_, achievementIds) => {
      const seen = new Set(achievementIds);
      queryClient.setQueryData<GetAchievementsResponse>(achievementKeys.all, (cached) =>
        cached
          ? {
              ...cached,
              unseen: cached.unseen.filter((item) => !seen.has(item.achievement_id)),
            }
          : cached,
      );
    },
  });
}
