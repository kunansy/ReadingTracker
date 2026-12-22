// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import type { GetAchievementsResponse, UnseenItem } from "../api/schema";
import { MOTION_STORAGE_KEY } from "../motion/motionPreference";
import { Toaster, type ToasterEnvironment, ToasterProvider, useToast } from "../motion/Toaster";
import { type Reply, requestsTo, stubApi } from "../test/api";
import { AchievementAnnouncer, type AnnouncerEnvironment } from "./AchievementAnnouncer";
import { achievementKeys } from "./queries";
import { achievements } from "./testData";

vi.mock("../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../api/client")>);
});

const BASE = "/api/v1/system/achievements";
const CENTER = { x: 500, y: 400 };
const NOTES: UnseenItem = {
  achievement_id: "018e0000-0000-7000-8000-000000000001",
  kind: "notes_total",
  threshold: 3360,
  period: null,
  earned_at: "2026-12-19",
};
const WEEK: UnseenItem = {
  achievement_id: "018e0000-0000-7000-8000-000000000002",
  kind: "week_notes",
  threshold: 1,
  period: "2026-12-14",
  earned_at: "2026-12-19",
};

interface SeenStub {
  /** The status of every answer, or of each answer in turn. */
  status?: number | number[];
  /** What the list answers when it is read again. */
  listed?: GetAchievementsResponse;
}

function setup(awarded: GetAchievementsResponse, seen: SeenStub = {}) {
  const seenBodies: unknown[] = [];
  const statuses = [seen.status ?? 200].flat();
  let answered = 0;
  const fetchMock = stubApi({
    [BASE]: { body: seen.listed ?? achievements() },
    [`POST ${BASE}/award`]: { body: awarded },
    [`POST ${BASE}/seen`]: () => {
      const status = statuses[Math.min(answered, statuses.length - 1)] ?? 200;
      answered += 1;
      return { status, body: { seen: 1 } };
    },
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const burst = vi.fn();
  const env: AnnouncerEnvironment = { burst, viewportCenter: () => CENTER };
  render(
    <QueryClientProvider client={queryClient}>
      <ToasterProvider>
        <AchievementAnnouncer env={env} />
        <Toaster />
      </ToasterProvider>
    </QueryClientProvider>,
  );
  const seenRequests = async () => {
    const requests = fetchMock.mock.calls
      .map(([request]) => request)
      .filter((request) => new URL(request.url).pathname === `${BASE}/seen`);
    for (const request of requests.slice(seenBodies.length)) {
      seenBodies.push(await request.clone().json());
    }
    return seenBodies;
  };
  return { queryClient, burst, fetchMock, seenRequests };
}

function toastLines(): (string | null)[] {
  return [...document.querySelectorAll(".toast p")].map((line) => line.textContent);
}

describe("AchievementAnnouncer", () => {
  beforeEach(() => {
    localStorage.clear();
    // jsdom has no modal dialogs.
    HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
      this.open = true;
    };
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("nothing earned announces nothing", async () => {
    const { burst, fetchMock } = setup(achievements());

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));

    expect(toastLines()).toEqual([]);
    expect(burst).not.toHaveBeenCalled();
  });

  test("one achievement is a toast with its name, then it is seen", async () => {
    const { burst, seenRequests } = setup(achievements({ unseen: [NOTES] }));

    await screen.findByText("3,360 notes written");

    expect(toastLines()).toEqual(["3,360 notes written", "Achievement earned."]);
    expect(document.querySelector(".toast")?.className).toContain("toast--milestone");
    expect(burst).toHaveBeenCalledExactlyOnceWith(CENTER, "large");
    await waitFor(async () =>
      expect(await seenRequests()).toEqual([{ achievement_ids: [NOTES.achievement_id] }]),
    );
  });

  test("several achievements share one toast", async () => {
    setup(achievements({ unseen: [NOTES, WEEK] }));

    await screen.findByText("2 achievements earned");

    expect(toastLines()).toEqual([
      "2 achievements earned",
      "3,360 notes written · 1 note this week",
    ]);
  });

  test("an achievement is announced once even when marking it seen fails", async () => {
    // The list is read again after the refusal, now with one more achievement.
    const { burst } = setup(achievements({ unseen: [NOTES] }), {
      status: 403,
      listed: achievements({ unseen: [NOTES, WEEK] }),
    });

    await screen.findByText("1 note this week");

    expect(toastLines()).toEqual([
      "3,360 notes written",
      "Achievement earned.",
      "1 note this week",
      "Achievement earned.",
    ]);
    expect(burst).toHaveBeenCalledTimes(2);
  });

  test("an achievement seen elsewhere does not keep the others unseen", async () => {
    const { seenRequests } = setup(achievements({ unseen: [NOTES, WEEK] }), {
      status: [409, 200],
      listed: achievements({ unseen: [WEEK] }),
    });

    await screen.findByText("2 achievements earned");

    await waitFor(async () =>
      expect(await seenRequests()).toEqual([
        { achievement_ids: [NOTES.achievement_id, WEEK.achievement_id] },
        { achievement_ids: [WEEK.achievement_id] },
      ]),
    );
  });

  test("a read that began before the award does not put the older list back", async () => {
    let answerList: (reply: Reply) => void = () => undefined;
    const listed = new Promise<Reply>((resolve) => {
      answerList = resolve;
    });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const awarded = achievements({ unseen: [NOTES] });
    const fetchMock = stubApi({
      [BASE]: () => listed,
      [`POST ${BASE}/award`]: { body: awarded },
      // Never answered: marking as seen changes the cache too.
      [`POST ${BASE}/seen`]: () => new Promise<Reply>(() => undefined),
    });
    render(
      <QueryClientProvider client={queryClient}>
        <AchievementAnnouncer env={{ burst: vi.fn(), viewportCenter: () => CENTER }} />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(queryClient.getQueryData(achievementKeys.all)).toEqual(awarded));
    expect(requestsTo(fetchMock, BASE)).toHaveLength(1);

    await act(async () => {
      answerList({ body: achievements() });
      // The answer passes through several promises before it could reach the cache.
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(queryClient.getQueryData(achievementKeys.all)).toEqual(awarded);
  });

  test("the playful tone shows a dialog and marks it seen when closed", async () => {
    localStorage.setItem(MOTION_STORAGE_KEY, "playful");
    window.dispatchEvent(new StorageEvent("storage", { key: MOTION_STORAGE_KEY }));
    const { seenRequests, burst } = setup(achievements({ unseen: [NOTES, WEEK] }));

    const dialog = await screen.findByRole("dialog", { name: "2 achievements earned" });

    expect([...dialog.querySelectorAll("li")].map((item) => item.textContent)).toEqual([
      "3,360 notes written",
      "1 note this week",
    ]);
    expect(toastLines()).toEqual([]);
    expect(burst).not.toHaveBeenCalled();
    expect(await seenRequests()).toEqual([]);

    fireEvent(dialog, new Event("close"));

    expect(burst).toHaveBeenCalledExactlyOnceWith(CENTER, "large");

    await waitFor(async () =>
      expect(await seenRequests()).toEqual([
        { achievement_ids: [NOTES.achievement_id, WEEK.achievement_id] },
      ]),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("a toast under the dialog waits for it to close", async () => {
    localStorage.setItem(MOTION_STORAGE_KEY, "playful");
    window.dispatchEvent(new StorageEvent("storage", { key: MOTION_STORAGE_KEY }));
    stubApi({
      [BASE]: { body: achievements() },
      [`POST ${BASE}/award`]: { body: achievements({ unseen: [NOTES] }) },
      [`POST ${BASE}/seen`]: { body: { seen: 1 } },
    });
    const running = new Set<number>();
    let lastHandle = 0;
    const timers: ToasterEnvironment = {
      setTimer: () => {
        lastHandle += 1;
        running.add(lastHandle);
        return lastHandle;
      },
      clearTimer: (handle) => running.delete(handle),
    };
    function SaveButton() {
      const { showToast } = useToast();
      return <button onClick={() => showToast({ message: "Note saved." })}>Save</button>;
    }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ToasterProvider env={timers}>
          <SaveButton />
          <AchievementAnnouncer env={{ burst: vi.fn(), viewportCenter: () => CENTER }} />
          <Toaster />
        </ToasterProvider>
      </QueryClientProvider>,
    );
    const dialog = await screen.findByRole("dialog", { name: "Achievement earned" });

    fireEvent.click(screen.getByText("Save"));
    expect(toastLines()).toEqual(["Note saved."]);
    expect(running.size).toBe(0);

    fireEvent(dialog, new Event("close"));
    expect(running.size).toBe(1);
  });
});
