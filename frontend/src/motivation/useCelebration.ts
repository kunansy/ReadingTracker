import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import type { GetOverviewResponse } from "../api/schema";
import { burstFrom, type BurstOrigin, viewportCenter } from "../lib/celebrate";
import { useToast } from "../motion/Toaster";
import { overviewOptions, systemKeys } from "../system/queries";
import { type Action, describeEffect, type Effect, plainEffect } from "./describeEffect";
import { useAwardAchievements } from "./queries";

export interface CelebrationEnvironment {
  burst: typeof burstFrom;
  viewportCenter: () => BurstOrigin;
}

const browserEnvironment: CelebrationEnvironment = {
  burst: burstFrom,
  viewportCenter,
};

/**
 * Reports what a finished action has changed: a toast with its effect on the day, a burst
 * of particles and the achievements it has earned. Call it once the action has succeeded.
 */
export function useCelebration(
  env: CelebrationEnvironment = browserEnvironment,
): (action: Action) => Promise<void> {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const { mutate: award } = useAwardAchievements();

  return useCallback(
    async (action) => {
      const before = queryClient.getQueryData<GetOverviewResponse>(systemKeys.overview);

      let effect: Effect;
      try {
        // The action has made the overview stale: this joins the read that follows it.
        const after = await queryClient.query({ ...overviewOptions(), staleTime: 0 });
        effect = describeEffect(action, before, after);
      } catch {
        // The action itself has succeeded: it is still reported, without its effect on the day.
        effect = plainEffect(action);
      }

      showToast({
        message: effect.message,
        ...(effect.detail === null ? {} : { detail: effect.detail }),
        tone: effect.isBig ? "milestone" : "success",
      });
      env.burst(env.viewportCenter(), effect.isBig ? "large" : "small");
      award();
    },
    [queryClient, showToast, award, env],
  );
}
