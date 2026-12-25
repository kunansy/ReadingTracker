import { expect, type Page, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";

const STORAGE_KEY = "motion";
const LIST_PAGES = [
  { path: "/materials/queue", item: ".queue-item" },
  { path: "/materials/reading", item: ".material.reading" },
  { path: "/materials/completed", item: ".material" },
  { path: "/materials/repeat", item: ".repeat" },
  { path: "/materials/rereading", item: ".material.rereading" },
  { path: "/notes", item: ".note" },
  { path: "/reading_logs", item: ".record" },
  { path: "/cards", item: ".card" },
];

async function openSettings(page: Page): Promise<void> {
  await mockApi(page);
  await page.goto("/system/settings");
  await expect(page.getByRole("group", { name: "Motion" })).toBeVisible();
}

function runningAnimations(page: Page, selector: string): Promise<number[]> {
  return page
    .locator(selector)
    .evaluateAll((items) => items.map((item) => item.getAnimations().length));
}

test.describe("motion", () => {
  test("is calm by default", async ({ page }) => {
    await openSettings(page);

    await expect(page.getByRole("radio", { name: "Calm" })).toBeChecked();
    await expect(page.locator("html")).toHaveAttribute("data-motion", "calm");
  });

  test("keeps the chosen playful motion after a reload", async ({ page }) => {
    await openSettings(page);

    await page.getByRole("radio", { name: "Playful" }).check({ force: true });

    await expect(page.locator("html")).toHaveAttribute("data-motion", "playful");
    expect(await page.evaluate((key) => localStorage.getItem(key), STORAGE_KEY)).toBe("playful");

    await page.reload();

    await expect(page.getByRole("radio", { name: "Playful" })).toBeChecked();
    await expect(page.locator("html")).toHaveAttribute("data-motion", "playful");
  });

  test("going back to calm motion is kept as well", async ({ page }) => {
    await openSettings(page);
    await page.getByRole("radio", { name: "Playful" }).check({ force: true });

    await page.getByRole("radio", { name: "Calm" }).check({ force: true });
    await page.reload();

    await expect(page.locator("html")).toHaveAttribute("data-motion", "calm");
  });

  for (const { path, item } of LIST_PAGES) {
    test(`list items of ${path} rise in with a stagger`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "no-preference" });
      await mockApi(page);
      await page.goto(path);
      const items = page.locator(`${item}.motion-rise-in`);
      await expect(items.first()).toBeVisible();

      const delays = await items.evaluateAll((elements) =>
        elements.map((element) => getComputedStyle(element).animationDelay),
      );

      expect(delays.slice(0, 2)).toEqual(["0s", "0.04s"]);
      expect(
        await items.first().evaluate((element) => getComputedStyle(element).animationName),
      ).toBe("rise-in");
    });

    test(`list items of ${path} stay still under reduced motion`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await mockApi(page);
      await page.goto(path);
      await expect(page.locator(item).first()).toBeVisible();

      const counts = await runningAnimations(page, `${item}, main`);

      expect(counts.length).toBeGreaterThan(1);
      expect(counts.every((count) => count === 0)).toBe(true);
      // A finished animation is not running any more: the style itself must have none.
      const names = await page
        .locator(item)
        .evaluateAll((elements) =>
          elements.map((element) => getComputedStyle(element).animationName),
        );
      expect(names.every((name) => name === "none")).toBe(true);
    });
  }
});
