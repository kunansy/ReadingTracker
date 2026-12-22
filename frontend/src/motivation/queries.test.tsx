// @vitest-environment jsdom
import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { ACHIEVEMENTS_SEEN_MAX_ITEMS } from "../api/constraints";
import type { GetAchievementsResponse, UnseenItem } from "../api/schema";
import { createQueryClient } from "../auth/queryClient";
import { systemKeys } from "../system/queries";
import { type Reply, stubApi } from "../test/api";
import { achievementKeys, useAwardAchievements, useMarkAchievementsSeen } from "./queries";
import { achievements, overview } from "./testData";

vi.mock("../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../api/client")>);
});

const BASE = "/api/v1/system/achievements";

function unseenItem(index: number): UnseenItem {
  return {
    achievement_id: `018e0000-0000-7000-8000-${String(index).padStart(12, "0")}`,
    kind: "notes_total",
    threshold: index + 1,
    period: null,
    earned_at: "2026-12-19",
  };
}

function idsOf(items: readonly UnseenItem[]): string[] {
  return items.map((item) => item.achievement_id);
}

const [FIRST, SECOND] = [unseenItem(0), unseenItem(1)];

function seededClient(unseen: UnseenItem[]): QueryClient {
  const queryClient = createQueryClient();
  queryClient.setQueryData(systemKeys.overview, overview());
  queryClient.setQueryData(achievementKeys.all, achievements({ unseen }));
  return queryClient;
}

function wrapperOf(queryClient: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
  };
}

function isOverviewStale(queryClient: QueryClient): boolean | undefined {
  return queryClient.getQueryState(systemKeys.overview)?.isInvalidated;
}

/** Marks the achievements as seen; `replies` answer the requests in turn. */
async function markSeen(
  unseen: UnseenItem[],
  { replies = [], listed = [] }: { replies?: Reply[]; listed?: UnseenItem[] } = {},
) {
  const bodies: string[][] = [];
  stubApi({
    [BASE]: { body: achievements({ unseen: listed }) },
    [`POST ${BASE}/seen`]: async (request) => {
      const body = (await request.json()) as { achievement_ids: string[] };
      const reply = replies[bodies.length] ?? { body: { seen: body.achievement_ids.length } };
      bodies.push(body.achievement_ids);
      return reply;
    },
  });
  const queryClient = seededClient(unseen);
  const { result } = renderHook(() => useMarkAchievementsSeen(), {
    wrapper: wrapperOf(queryClient),
  });

  act(() => {
    result.current.mutate(idsOf(unseen));
  });
  await waitFor(() => expect(result.current.isIdle || result.current.isPending).toBe(false));

  return { bodies, queryClient, isSuccess: result.current.isSuccess };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("useMarkAchievementsSeen", () => {
  test("sends no more ids at once than the API accepts", async () => {
    const unseen = Array.from({ length: ACHIEVEMENTS_SEEN_MAX_ITEMS + 1 }, (_, index) =>
      unseenItem(index),
    );

    const { bodies, isSuccess } = await markSeen(unseen);

    expect(isSuccess).toBe(true);
    expect(bodies.map((ids) => ids.length)).toEqual([100, 1]);
    expect(bodies.flat()).toEqual(idsOf(unseen));
  });

  test("sends nothing more after a conflict when all of them are seen", async () => {
    const { bodies, isSuccess } = await markSeen([FIRST, SECOND], {
      replies: [{ status: 409, body: { detail: "already seen" } }],
    });

    expect(isSuccess).toBe(true);
    expect(bodies).toEqual([idsOf([FIRST, SECOND])]);
  });

  test("takes the seen ones out of the cached list", async () => {
    const { queryClient } = await markSeen([FIRST, SECOND]);

    const cached = queryClient.getQueryData<GetAchievementsResponse>(achievementKeys.all);
    expect(cached?.unseen).toEqual([]);
  });

  test("makes the cached list stale when it fails", async () => {
    const { queryClient, isSuccess } = await markSeen([FIRST], {
      replies: [{ status: 500, body: { detail: "Database error" } }],
    });

    expect(isSuccess).toBe(false);
    expect(queryClient.getQueryState(achievementKeys.all)?.isInvalidated).toBe(true);
    const cached = queryClient.getQueryData<GetAchievementsResponse>(achievementKeys.all);
    expect(cached?.unseen).toEqual([FIRST]);
  });

  test("keeps the numbers of the day fresh", async () => {
    const { queryClient, isSuccess } = await markSeen([FIRST]);

    expect(isSuccess).toBe(true);
    expect(isOverviewStale(queryClient)).toBe(false);
  });
});

describe("useAwardAchievements", () => {
  test("keeps the numbers of the day fresh", async () => {
    stubApi({ [`POST ${BASE}/award`]: { body: achievements() } });
    const queryClient = seededClient([]);
    const { result } = renderHook(() => useAwardAchievements(), {
      wrapper: wrapperOf(queryClient),
    });

    act(() => {
      result.current.mutate();
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(isOverviewStale(queryClient)).toBe(false);
  });
});
