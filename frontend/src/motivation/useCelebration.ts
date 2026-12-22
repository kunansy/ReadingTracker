import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import type { GetOverviewResponse } from "../api/schema";
import { burstFrom, type BurstOrigin } from "../lib/celebrate";
import { useToast } from "../motion/Toaster";
import { fetchOverview, systemKeys } from "../system/queries";
import { type Action, describeEffect, type Effect, plainEffect } from "./describeEffect";
import { useAwardAchievements } from "./queries";

export interface CelebrationEnvironment {
  burst: typeof burstFrom;
  viewportCenter: () => BurstOrigin;
}

const browserEnvironment: CelebrationEnvironment = {
  burst: burstFrom,
  viewportCenter: () => ({ x: window.innerWidth / 2, y: window.innerHeight / 2 }),
};

/**
 * Reports what a finished action has changed: a toast with its effect on the day, a burst
 * of particles and the achievements it has earned. Call it once the action has succeeded;
 * `origin` is the element the particles start from, the centre of the screen without one.
 */
export function useCelebration(
  env: CelebrationEnvironment = browserEnvironment,
): (action: Action, origin?: Element | null) => Promise<void> {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const { mutate: award } = useAwardAchievements();

  return useCallback(
    async (action, origin) => {
      const before = queryClient.getQueryData<GetOverviewResponse>(systemKeys.overview);
      // Read where the button is now: the page may have changed by the time the overview comes.
      const from = origin?.getBoundingClientRect() ?? env.viewportCenter();

      let effect: Effect;
      try {
        // A fetch of its own: the query may be joined to one that began before the action.
        const after = await fetchOverview();
        queryClient.setQueryData<GetOverviewResponse>(systemKeys.overview, after);
        effect = describeEffect(action, before, after);
      } catch {
        // The action itself has succeeded: it is still reported, without its effect on the day.
        effect = plainEffect(action);
      }

      showToast({
        message: effect.message,
        detail: effect.detail ?? undefined,
        tone: effect.isBig ? "milestone" : "success",
      });
      env.burst(from, effect.isBig ? "large" : "small");
      award();
    },
    [queryClient, showToast, award, env],
  );
}
