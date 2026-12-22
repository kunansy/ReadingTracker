// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import type { GetOverviewResponse, GetSystemSummaryResponse } from "../../../api/schema";
import { renderAt, requestsTo, stubApi } from "../../../test/api";
import { Overview } from "./Overview";

vi.mock("../../../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../../../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../../../api/client")>);
});

const OVERVIEW_PATH = "/api/v1/system/analytics/overview";
const SUMMARY_PATH = "/api/v1/system/summary";

const OVERVIEW: GetOverviewResponse = {
  today: "2026-12-19",
  pages_today: 42,
  notes_today: 0,
  reading_streak: { current: 5, longest: 61 },
  notes_streak: { current: 0, longest: 9 },
  pages_this_month: 610,
  projected_pages: 320,
  notes_this_month: 3,
  best_notes_month: { month: "2026-03-01", amount: 31 },
  outline_ready: 4,
  total_pages: 68_887,
  total_notes: 1512,
  active_days: 1157,
  pages_goal: 40,
  notes_goal: 1,
  repeat_streak: { current: 0, longest: 4 },
  repeats_today: 0,
  repeat_due: 3,
  pages_last_7_days: 260,
  pages_previous_7_days: 200,
  notes_last_7_days: 1,
  notes_previous_7_days: 2,
  best_pages_month: { month: "2024-10-01", amount: 2140 },
  closest_material: {
    material_id: "018e0000-0000-7000-8000-000000000001",
    title: "Designing Data-Intensive Applications",
    remaining_pages: 12,
  },
};

const SUMMARY: GetSystemSummaryResponse = {
  tracker_statistics: {
    started_at: "2020-12-12",
    finished_at: "2026-12-19",
    duration: 2199,
    duration_period: "6 years, 9 days",
    active_days: 1157,
    mean: 46.67,
    median: 30,
    pages_read: { book: 20_138, lecture: 45_696, course: 104 },
    materials_completed: { book: 111, lecture: 826 },
    total_materials_completed: 937,
    total_pages_read: 65_938,
    max_log_record: {
      log_id: "018f0000-0000-7000-8000-000000000001",
      material_id: "018f0000-0000-7000-8000-000000000002",
      material_title: "SICP",
      count: 266,
      date: "2026-05-10",
    },
  },
};

function renderOverview(overview: Partial<GetOverviewResponse> = {}, summary = SUMMARY) {
  const fetchMock = stubApi({
    [OVERVIEW_PATH]: { body: { ...OVERVIEW, ...overview } },
    [SUMMARY_PATH]: { body: summary },
  });
  renderAt(<Overview chartsId="charts" />, "/system");
  return fetchMock;
}

async function steps(): Promise<(string | null)[]> {
  const list = await screen.findByRole("list", { name: "Next steps" });
  return [...list.querySelectorAll("li")].map((item) => item.textContent);
}

function openTotals(): void {
  const details = screen.getByText("All-time totals").closest("details");
  if (!details) {
    throw new Error("No totals block");
  }
  details.open = true;
  fireEvent(details, new Event("toggle"));
}

describe("Overview", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("shows the streaks, today and the month", async () => {
    renderOverview();
    await screen.findByText("Reading streak");

    const tiles = [...document.querySelectorAll(".tile")].map((tile) =>
      [...tile.querySelectorAll("p")].map((line) => line.textContent),
    );
    expect(tiles).toEqual([
      ["Reading streak", "5 days", "longest: 61 days"],
      ["Notes streak", "0 days", "longest: 9 days"],
      ["Today", "42 pages", "0 notes"],
      ["This month", "610 pages", "3 notes"],
    ]);
    expect(document.querySelector(".overview__totals")?.textContent).toBe(
      "68,887 pages read, 1,512 notes written, 1,157 days of reading so far.",
    );
  });

  test("invites to the next step instead of naming what was missed", async () => {
    renderOverview();

    expect(await steps()).toEqual([
      "One note today starts a new streak.",
      "4 finished materials already have notes: an outline is one step away. See them",
      "3 notes this month. Your best so far: 31 in Mar 2026.",
      "At your usual pace: about 320 more pages by the end of the month.",
    ]);
    expect(screen.getByRole("link", { name: "See them" }).getAttribute("href")).toBe(
      "/system?chart=almost-outlined",
    );
    expect(document.body.textContent).not.toMatch(/lost|missed|zero days|would be/i);
  });

  test("the link to the candidates keeps the rest of the address", async () => {
    stubApi({ [OVERVIEW_PATH]: { body: OVERVIEW } });
    renderAt(<Overview chartsId="charts" />, "/system?last_days=7&chart=notes");

    expect((await screen.findByRole("link", { name: "See them" })).getAttribute("href")).toBe(
      "/system?last_days=7&chart=almost-outlined",
    );
  });

  test("the nearest milestone is one of the steps", async () => {
    stubApi({
      [OVERVIEW_PATH]: { body: OVERVIEW },
      "/api/v1/system/achievements": {
        body: {
          ladders: [
            {
              kind: "notes_total",
              value: 3359,
              level: 337,
              last_threshold: 3350,
              last_earned_at: "2026-11-02",
              next_threshold: 3360,
            },
          ],
          periods: [],
          unseen: [],
        },
      },
    });
    renderAt(<Overview chartsId="charts" />, "/system");

    const link = await screen.findByRole("link", { name: "All achievements" });
    expect(link.getAttribute("href")).toBe("/system/achievements");
    expect(link.closest("li")?.textContent).toBe(
      "Next milestone: 3,360 notes written, 1 to go. All achievements",
    );
  });

  test("a running notes streak is one note from growing", async () => {
    renderOverview({ notes_streak: { current: 3, longest: 9 } });

    expect((await steps())[0]).toBe("One note today makes it 4 days in a row.");
  });

  test("a note written today is counted into the streak", async () => {
    renderOverview({ notes_today: 2, notes_streak: { current: 4, longest: 9 } });

    expect((await steps())[0]).toBe("2 notes today: the streak stands at 4 days.");
  });

  test("a record month is called one", async () => {
    renderOverview({ notes_this_month: 31, outline_ready: 1, projected_pages: 0 });

    expect((await steps()).slice(1)).toEqual([
      "1 finished material already has notes: an outline is one step away. See them",
      "This is your best month for notes: 31.",
    ]);
  });

  test("without notes and materials only the first step stays", async () => {
    renderOverview({ best_notes_month: null, outline_ready: 0, projected_pages: 0 });

    expect(await steps()).toEqual(["One note today starts a new streak."]);
  });

  test("the all-time totals are asked for only when they are opened", async () => {
    const fetchMock = renderOverview();
    await screen.findByText("Reading streak");
    expect(requestsTo(fetchMock, SUMMARY_PATH)).toHaveLength(0);

    openTotals();

    expect(await screen.findByText("Tracking since")).toBeTruthy();
    expect(requestsTo(fetchMock, SUMMARY_PATH)).toHaveLength(1);
    const totals = [...document.querySelectorAll(".totals__list > div")].map(
      (row) => `${row.querySelector("dt")?.textContent}: ${row.querySelector("dd")?.textContent}`,
    );
    expect(totals).toEqual([
      "Tracking since: Dec 12, 2020 (6 years, 9 days)",
      "Active days: 1,157",
      "Materials completed: 937",
      "Books: 20,138 pages, 111 completed",
      "Lectures: 45,696 minutes, 826 completed",
      "Courses: 104 lectures",
      "Best day: 266 on May 10, 2026, «SICP»",
    ]);
  });

  test("an empty reading log says so", async () => {
    renderOverview({}, { tracker_statistics: null });
    await screen.findByText("Reading streak");

    openTotals();

    expect(await screen.findByText(/The reading log is empty/)).toBeTruthy();
  });

  test("totals without a best day skip it", async () => {
    const statistics = SUMMARY.tracker_statistics;
    renderOverview(
      {},
      { tracker_statistics: statistics ? { ...statistics, max_log_record: null } : null },
    );
    await screen.findByText("Reading streak");

    openTotals();

    await screen.findByText("Tracking since");
    expect(screen.queryByText("Best day")).toBeNull();
  });

  test("reports a failed overview and failed totals", async () => {
    stubApi({
      [OVERVIEW_PATH]: { status: 500, body: { detail: "boom" } },
      [SUMMARY_PATH]: { status: 500, body: { detail: "boom" } },
    });
    renderAt(<Overview chartsId="charts" />, "/system");

    expect((await screen.findByRole("alert")).textContent).toContain("Could not load the overview");

    openTotals();

    expect(await screen.findByText(/Could not load the totals/)).toBeTruthy();
  });
});
