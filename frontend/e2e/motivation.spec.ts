import { expect, type Page, test } from "@playwright/test";

import { ACHIEVEMENTS, OVERVIEW } from "./support/analyticsMocks";
import { mockApi, mockUuid } from "./support/mockApi";

const MATERIAL_ID = mockUuid("material", 0);
const OVERVIEW_URL = "**/api/v1/system/analytics/overview";
const ACHIEVEMENTS_URL = "**/api/v1/system/achievements";
const AWARD_URL = "**/api/v1/system/achievements/award";
const SEEN_URL = "**/api/v1/system/achievements/seen";
const UNSEEN = {
  achievement_id: mockUuid("achievement", 0),
  kind: "notes_total",
  threshold: 3360,
  period: null,
  earned_at: OVERVIEW.today,
};
const EARNED = { ...ACHIEVEMENTS, unseen: [UNSEEN] };

/** Serves an achievement not shown yet and collects the ids the page marks as seen. */
async function earnAchievement(page: Page): Promise<string[][]> {
  const seen: string[][] = [];
  await page.route(ACHIEVEMENTS_URL, (route) => route.fulfill({ json: EARNED }));
  await page.route(AWARD_URL, (route) => route.fulfill({ json: EARNED }));
  await page.route(SEEN_URL, (route) => {
    const body = route.request().postDataJSON() as { achievement_ids: string[] };
    seen.push(body.achievement_ids);
    return route.fulfill({ json: { seen: body.achievement_ids.length } });
  });
  return seen;
}

test.describe("motivation strip", () => {
  test("shows the day and the next step on a page", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/queue");

    const strip = page.getByRole("complementary", { name: "Today" });
    await expect(strip.getByRole("img", { name: "Daily goal: 42 of 40 pages" })).toBeVisible();
    await expect(strip.getByRole("link")).toHaveAttribute(
      "href",
      /^\/(reading_logs|notes|materials)/,
    );
  });

  test("keeps its height while the numbers load", async ({ page }) => {
    await mockApi(page);
    let release: () => void = () => {};
    const isReleased = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(OVERVIEW_URL, async (route) => {
      await isReleased;
      await route.fulfill({ json: OVERVIEW });
    });
    await page.goto("/materials/queue");
    const strip = page.getByRole("complementary", { name: "Today" });
    await expect(strip).toHaveAttribute("aria-busy", "true");
    const before = await page.getByRole("main").boundingBox();

    release();
    await expect(strip.getByRole("link")).toBeVisible();

    const after = await page.getByRole("main").boundingBox();
    expect(after?.y).toBe(before?.y);
  });

  test("a long title does not make it higher", async ({ page }) => {
    await mockApi(page);
    let release: () => void = () => {};
    const isReleased = new Promise<void>((resolve) => {
      release = resolve;
    });
    const title = "A very long title of a book ".repeat(9).trim();
    const idle = { current: 0, longest: 0 };
    await page.route(OVERVIEW_URL, async (route) => {
      await isReleased;
      await route.fulfill({
        json: {
          ...OVERVIEW,
          // No streak: in the evening one at risk would take the place of the material.
          reading_streak: idle,
          notes_streak: idle,
          repeat_streak: idle,
          closest_material: {
            material_id: MATERIAL_ID,
            title,
            material_type: "book",
            remaining_pages: 5,
            remaining_days: 1,
          },
        },
      });
    });
    await page.goto("/materials/queue");
    const strip = page.getByRole("complementary", { name: "Today" });
    await expect(strip).toHaveAttribute("aria-busy", "true");
    const before = await page.getByRole("main").boundingBox();

    release();
    await expect(strip.getByRole("link")).toContainText(title);

    const after = await page.getByRole("main").boundingBox();
    expect(after?.y).toBe(before?.y);
  });
});

test.describe("celebration", () => {
  test("a saved note is reported with its effect on the streak", async ({ page }) => {
    await mockApi(page);
    let hasNote = false;
    await page.route(OVERVIEW_URL, (route) =>
      route.fulfill({
        json: hasNote
          ? { ...OVERVIEW, notes_today: 1, notes_streak: { current: 1, longest: 9 } }
          : OVERVIEW,
      }),
    );
    await page.route("**/api/v1/notes/add", (route) => {
      hasNote = true;
      return route.fulfill({ status: 201, json: { note_id: mockUuid("note", 0) } });
    });
    await page.goto(`/notes/add?material_id=${MATERIAL_ID}`);
    await expect(page.getByText("This note starts a new notes streak.")).toBeVisible();

    await page.getByLabel("Content").fill("A thought worth keeping");
    await page.getByRole("button", { name: "Add", exact: true }).click();

    const toaster = page.locator(".toaster");
    await expect(toaster).toContainText("Note saved.");
    await expect(toaster).toContainText("Notes streak: 1 day.");
    // toBeVisible() does not look at the opacity.
    await expect(toaster.locator(".toast").first()).toHaveCSS("opacity", "1");
    await expect(page.getByRole("complementary", { name: "Today" })).toContainText("1 note");
  });

  test("the playful tone throws particles", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.addInitScript(() => localStorage.setItem("motion", "playful"));
    await mockApi(page);
    await page.goto(`/notes/add?material_id=${MATERIAL_ID}`);

    await page.getByLabel("Content").fill("A thought worth keeping");
    await page.getByRole("button", { name: "Add", exact: true }).click();

    await expect(page.locator(".celebrate-particle")).not.toHaveCount(0);
  });

  test("the text of a celebration stays with reduced motion", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    // The calm tone has no particles for a small success, with reduced motion or without.
    await page.addInitScript(() => localStorage.setItem("motion", "playful"));
    await mockApi(page);
    await page.goto(`/notes/add?material_id=${MATERIAL_ID}`);

    await page.getByLabel("Content").fill("A thought worth keeping");
    await page.getByRole("button", { name: "Add", exact: true }).click();

    await expect(page.locator(".toaster")).toContainText("Note saved.");
    // Counted at once: a retrying assertion would wait until the particles are gone.
    expect(await page.locator(".celebrate-particle").count()).toBe(0);
  });
});

test.describe("achievements", () => {
  test("a new achievement is announced once in a toast and marked as seen", async ({ page }) => {
    await mockApi(page);
    const seen = await earnAchievement(page);
    await page.goto("/materials/queue");

    await expect(page.locator(".toaster")).toContainText("3,360 notes written");
    await expect.poll(() => seen).toEqual([[UNSEEN.achievement_id]]);

    await page.getByRole("link", { name: "Reading", exact: true }).first().click();
    await expect(page).toHaveURL(/\/materials\/reading/);
    expect(seen).toHaveLength(1);
  });

  test("a change of section does not announce it again", async ({ page }) => {
    await mockApi(page);
    await earnAchievement(page);
    // A reader who may not write: the achievement stays unseen on the server.
    await page.route(SEEN_URL, (route) => route.fulfill({ status: 403, json: { detail: "no" } }));
    await page.goto("/materials/queue");
    const toasts = page.locator(".toaster .toast");
    await expect(toasts).toHaveCount(1);

    await page.getByRole("complementary", { name: "Today" }).getByRole("link").click();

    await expect(page).toHaveURL(/\/reading_logs\/add/);
    await expect(page.getByRole("button", { name: "Add", exact: true })).toBeVisible();
    await expect(toasts).toHaveCount(1);
    await expect(toasts).toContainText("3,360 notes written");
  });

  test("the playful tone announces it in a dialog", async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("motion", "playful"));
    await mockApi(page);
    const seen = await earnAchievement(page);
    await page.goto("/materials/queue");

    const dialog = page.getByRole("dialog", { name: "Achievement earned" });
    await expect(dialog).toContainText("3,360 notes written");
    expect(seen).toEqual([]);
    const box = await dialog.boundingBox();
    const viewportWidth = page.viewportSize()?.width ?? 0;
    expect(box?.x).toBeGreaterThanOrEqual(0);
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(viewportWidth);

    await dialog.getByRole("button", { name: "Keep going" }).click();

    await expect(dialog).toBeHidden();
    await expect.poll(() => seen).toEqual([[UNSEEN.achievement_id]]);
  });

  test("the page lists the milestones and the current periods", async ({ page }) => {
    await mockApi(page);
    await page.goto("/system/achievements");

    await expect(page.getByRole("heading", { name: "Achievements", exact: true })).toBeVisible();
    await expect(page.getByText("69,182 of 70,000 pages.")).toBeVisible();
    await expect(page.getByText("290 of 350 pages.")).toBeVisible();
  });
});
