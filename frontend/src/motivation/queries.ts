import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { GetAchievementsResponse } from "../api/schema";

const STALE_TIME_MS = 60_000;

export const achievementKeys = {
  all: ["achievements"],
} as const;

export function useAchievements() {
  return useQuery({
    queryKey: achievementKeys.all,
    queryFn: () => unwrap(api.GET("/api/v1/system/achievements")),
    staleTime: STALE_TIME_MS,
  });
}

/** Stores what the activity has earned by now; the answer replaces the cached achievements. */
export function useAwardAchievements() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/system/achievements/award")),
    onSuccess: (achievements) => {
      queryClient.setQueryData<GetAchievementsResponse>(achievementKeys.all, achievements);
    },
  });
}

export function useMarkAchievementsSeen() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (achievementIds: string[]) =>
      unwrap(
        api.POST("/api/v1/system/achievements/seen", {
          body: { achievement_ids: achievementIds },
        }),
      ),
    // One id seen elsewhere rejects the whole batch: the list is read again.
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
