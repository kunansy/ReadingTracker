// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import type { GetOverviewResponse } from "../api/schema";
import { systemKeys } from "../system/queries";
import { renderAt, stubApi } from "../test/api";
import { MotivationStrip } from "./MotivationStrip";
import { achievements, ladder, overview } from "./testData";

vi.mock("../api/client", async (importOriginal) => {
  const { withAbsoluteApi } = await import("../test/apiClient");
  return withAbsoluteApi(importOriginal<typeof import("../api/client")>);
});

const OVERVIEW_PATH = "/api/v1/system/analytics/overview";
const ACHIEVEMENTS_PATH = "/api/v1/system/achievements";
const MORNING = 9;
const EVENING = 20;

function renderStrip(
  fields: Partial<GetOverviewResponse> = {},
  { hour = MORNING, state = achievements() } = {},
) {
  stubApi({
    [OVERVIEW_PATH]: { body: overview(fields) },
    [ACHIEVEMENTS_PATH]: { body: state },
  });
  renderAt(<MotivationStrip getHour={() => hour} />, "/materials/reading");
}

function hint(): HTMLElement {
  const found = document.querySelector<HTMLElement>(".motivation__hint");
  if (!found) {
    throw new Error("No hint");
  }
  return found;
}

describe("MotivationStrip", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  test("keeps its place while the numbers load", () => {
    renderStrip();

    const strip = screen.getByRole("complementary", { name: "Today" });
    expect(strip.getAttribute("aria-busy")).toBe("true");
    expect(strip.childElementCount).toBe(0);
  });

  test("shows the goal of the day", async () => {
    renderStrip({ pages_today: 35 });

    expect(await screen.findByRole("img", { name: "Daily goal: 35 of 40 pages" })).toBeTruthy();
    expect(document.querySelector(".motivation__pages")?.textContent).toBe("3535 / 40 pages");
  });

  test("without a goal yet shows the pages of today", async () => {
    renderStrip({ pages_today: 1, pages_goal: 0 });

    expect(await screen.findByRole("img", { name: "1 page today" })).toBeTruthy();
  });

  test("shows the three streaks, the running ones lit", async () => {
    renderStrip({
      reading_streak: { current: 5, longest: 61 },
      repeat_streak: { current: 0, longest: 4 },
    });

    const streaks = within(await screen.findByRole("list", { name: "Streaks" })).getAllByRole(
      "listitem",
    );
    expect(streaks.map((item) => item.getAttribute("title"))).toEqual([
      "reading streak: 5 days, longest 61",
      "notes streak: 0 days, longest 0",
      "repeat streak: 0 days, longest 4",
    ]);
    expect(streaks.map((item) => item.querySelector(".streak-flame--lit") !== null)).toEqual([
      true,
      false,
      false,
    ]);
  });

  test.each([
    [0, "○ No note yet", false],
    [2, "✓ 2 notes", true],
  ])("with %i notes today the note reads «%s»", async (notes, text, isDone) => {
    renderStrip({ notes_today: notes });
    await screen.findByRole("list", { name: "Streaks" });

    const note = document.querySelector(".motivation__note");
    expect(note?.textContent).toBe(text);
    expect(note?.classList.contains("motivation__note--done")).toBe(isDone);
  });

  test("the step links to where it is done", async () => {
    renderStrip({ repeat_due: 3 });

    const link = await screen.findByRole("link", {
      name: "3 materials wait for a repeat for over a month.",
    });
    expect(link.getAttribute("href")).toBe("/materials/repeat");
    expect(hint().className).toBe("motivation__hint motivation__hint--repeat");
  });

  test("a step that only reports is plain text", async () => {
    renderStrip({ pages_last_7_days: 260, pages_previous_7_days: 200 });
    await screen.findByRole("list", { name: "Streaks" });

    expect(hint().textContent).toBe("30% more pages than the week before: keep the pace.");
    expect(within(hint()).queryByRole("link")).toBeNull();
  });

  test("a streak is at risk in the evening only", async () => {
    renderStrip({ notes_streak: { current: 4, longest: 9 } }, { hour: EVENING });
    await screen.findByRole("list", { name: "Streaks" });

    expect(hint().className).toContain("motivation__hint--risk");
  });

  test("a milestone in reach comes from the achievements", async () => {
    renderStrip(
      {},
      {
        state: achievements({
          ladders: [ladder({ kind: "notes_total", value: 3359, next_threshold: 3360 })],
        }),
      },
    );

    expect(
      await screen.findByRole("link", {
        name: "1 more note to the milestone: 3,360 notes written.",
      }),
    ).toBeTruthy();
  });

  test("a failed load is reported in place", async () => {
    stubApi({
      [OVERVIEW_PATH]: { status: 500, body: { detail: "lost" } },
      [ACHIEVEMENTS_PATH]: { body: achievements() },
    });
    renderAt(<MotivationStrip getHour={() => MORNING} />, "/");

    expect(await screen.findByText("Today's numbers could not be loaded.")).toBeTruthy();
  });

  test("a failed refresh keeps the numbers it could not refresh", async () => {
    let isDown = false;
    stubApi({
      [OVERVIEW_PATH]: () =>
        isDown ? { status: 500, body: { detail: "lost" } } : { body: overview({ pages_today: 7 }) },
      [ACHIEVEMENTS_PATH]: { body: achievements() },
    });
    const queryClient = renderAt(<MotivationStrip getHour={() => MORNING} />, "/");
    await screen.findByRole("img", { name: "Daily goal: 7 of 40 pages" });

    isDown = true;
    await queryClient.refetchQueries({ queryKey: systemKeys.overview });

    expect(queryClient.getQueryState(systemKeys.overview)?.status).toBe("error");
    expect(screen.getByRole("img", { name: "Daily goal: 7 of 40 pages" })).toBeTruthy();
    expect(screen.queryByText("Today's numbers could not be loaded.")).toBeNull();
  });
});
