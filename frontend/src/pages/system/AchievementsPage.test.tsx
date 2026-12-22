// @vitest-environment jsdom
import { act, cleanup, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import type { GetAchievementsResponse } from "../../api/schema";
import { achievements, ladder } from "../../motivation/testData";
import { renderAt, type Reply, stubApi } from "../../test/api";
import { AWARD_PATH } from "../../test/toaster";
import { AchievementsPage } from "./AchievementsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../api/client")>);
});

const PATH = "/api/v1/system/achievements";

const STATE: GetAchievementsResponse = achievements({
  ladders: [
    ladder({
      kind: "pages_total",
      value: 69_182,
      level: 72,
      last_threshold: 69_000,
      last_earned_at: "2026-12-18",
      next_threshold: 70_000,
    }),
    ladder({ kind: "outlines_total", next_threshold: 1 }),
    ladder({
      kind: "reading_streak",
      value: 5,
      level: 9,
      last_threshold: 60,
      last_earned_at: "2025-02-01",
      next_threshold: 90,
    }),
    ladder({
      kind: "best_day_pages",
      value: 42,
      level: 14,
      last_threshold: 306,
      last_earned_at: "2024-10-20",
      next_threshold: 307,
    }),
  ],
  periods: [
    {
      kind: "week_notes",
      period: "2026-12-14",
      value: 2,
      thresholds: [
        { threshold: 1, earned_at: "2026-12-15" },
        { threshold: 3, earned_at: null },
        { threshold: 7, earned_at: null },
      ],
    },
    {
      kind: "month_pages",
      period: "2026-12-01",
      value: 3100,
      thresholds: [
        { threshold: 1000, earned_at: "2026-12-07" },
        { threshold: 3000, earned_at: "2026-12-18" },
      ],
    },
  ],
});

function renderPage(reply: Reply = { body: STATE }, award: Reply = reply) {
  stubApi({ [PATH]: reply, [`POST ${AWARD_PATH}`]: award });
  renderAt(<AchievementsPage />, "/system/achievements");
}

function card(title: string): HTMLElement {
  const item = screen.getByText(title).closest("li");
  if (!item) {
    throw new Error(`No card of ${title}`);
  }
  return item;
}

function lines(item: HTMLElement): (string | null)[] {
  return [...item.querySelectorAll("p")].map((line) => line.textContent);
}

describe("AchievementsPage", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("a total shows its last level and the way to the next", async () => {
    renderPage();
    await screen.findByText("Milestones");

    expect(lines(card("Pages read"))).toEqual([
      "Pages read",
      "69,000 pages read",
      "72 levels, the last on Dec 18, 2026.",
      "69,182 of 70,000 pages.",
    ]);
    const bar = within(card("Pages read")).getByRole("progressbar");
    expect(bar.getAttribute("aria-valuenow")).toBe("99");
    expect(bar.getAttribute("aria-valuetext")).toBe("69,182 of 70,000 pages.");
  });

  test("a kind without a level is locked", async () => {
    renderPage();
    await screen.findByText("Milestones");

    expect(lines(card("Outlines"))).toEqual([
      "Outlines",
      "Not earned yet",
      "The first one is ahead.",
      "0 of 1 outline.",
    ]);
    expect(card("Outlines").className).toContain("milestone--locked");
  });

  test("a streak shows the run of now", async () => {
    renderPage();
    await screen.findByText("Milestones");

    expect(lines(card("Reading streak")).at(-1)).toBe("Now 5 days in a row, next at 90.");
  });

  test("a record shows today", async () => {
    renderPage();
    await screen.findByText("Milestones");

    expect(lines(card("Best day of reading"))).toEqual([
      "Best day of reading",
      "New best day: 306 pages",
      "14 levels, the last on Oct 20, 2024.",
      "Today: 42 pages.",
    ]);
  });

  test("a week shows its levels, the earned ones marked", async () => {
    renderPage();
    const week = await screen.findByRole("region", { name: "This week, from Dec 14" });

    expect(lines(within(week).getByText("Notes").closest("li") as HTMLElement)).toEqual([
      "Notes",
      "2 of 3 notes.",
    ]);
    const levels = within(week).getByRole("list", { name: "Notes: levels" });
    expect([...levels.querySelectorAll("li")].map((item) => item.textContent)).toEqual([
      "1, earned",
      "3, not earned",
      "7, not earned",
    ]);
  });

  test("a month with every level earned is complete", async () => {
    renderPage();
    const month = await screen.findByRole("region", { name: "Dec 2026" });

    expect(within(month).getByText("3,100 pages: every level earned.")).toBeTruthy();
    const bar = within(month).getByRole("progressbar");
    expect(bar.className).toContain("progress-bar--complete");
    expect(bar.getAttribute("aria-valuenow")).toBe("100");
  });

  test("no periods leave only the milestones", async () => {
    renderPage({ body: achievements({ ladders: STATE.ladders }) });
    await screen.findByText("Milestones");

    expect(screen.queryByText(/This week/)).toBeNull();
  });

  test("a failed load is reported", async () => {
    renderPage({ status: 500, body: { detail: "connection lost" } });

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Could not load the achievements");
  });

  test("shows what the award has just stored", async () => {
    const awarded = achievements({
      ladders: [
        ladder({
          kind: "outlines_total",
          value: 1,
          level: 1,
          last_threshold: 1,
          last_earned_at: "2026-12-22",
          next_threshold: 5,
        }),
      ],
    });
    renderPage({ body: STATE }, { body: awarded });

    expect(await screen.findByText("1 outline written")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  test("a failed award is reported next to the stored achievements", async () => {
    renderPage({ body: STATE }, { status: 500, body: { detail: "insert failed" } });

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The achievements could not be updated: insert failed",
    );
    expect(await screen.findByText("69,000 pages read")).toBeTruthy();
  });

  test("a reader who may not store achievements is not told about it", async () => {
    renderPage({ body: STATE }, { status: 403, body: { detail: "read only" } });

    await screen.findByText("69,000 pages read");
    await act(() => new Promise((resolve) => setTimeout(resolve, 0)));

    expect(screen.queryByRole("alert")).toBeNull();
  });
});
