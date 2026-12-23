import { expect, test, type Locator, type Page } from "@playwright/test";

import type { ReadingProgressItem } from "../src/api/schema";
import { mockApi, mockUuid } from "./support/mockApi";
import { MIN_TAP_PX, SUBPIXEL_TOLERANCE_PX } from "./support/tapTarget";

const FINISHED: ReadingProgressItem = {
  material_id: mockUuid("material", 0),
  percent_completed: 100,
  remaining_pages: 0,
  remaining_days: 0,
};
const PROGRESS_URL = "**/api/v1/materials/reading/progress";

/** Holds the progress, the generated one by default, until the returned function is called. */
async function holdProgress(page: Page, progress?: ReadingProgressItem): Promise<() => void> {
  let release: () => void = () => undefined;
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(PROGRESS_URL, async (route) => {
    await released;
    await (progress ? route.fulfill({ json: { items: [progress] } }) : route.fallback());
  });
  return () => {
    release();
  };
}

async function heightOf(card: Locator): Promise<number> {
  return card.evaluate((element) => (element as HTMLElement).offsetHeight);
}

test.describe("reading list", () => {
  test.beforeEach(async ({ page }) => {
    await mockApi(page);
  });

  for (const { name, progress } of [
    { name: "a material in the middle", progress: undefined },
    { name: "a finished material", progress: FINISHED },
  ]) {
    test(`the card of ${name} does not wait for the progress and does not jump`, async ({
      page,
    }) => {
      const release = await holdProgress(page, progress);
      await page.goto("/materials/reading");
      const card = page.locator(".material.reading").first();
      await expect(card.getByRole("button", { name: "Complete" })).toBeVisible();
      await expect(card.getByRole("progressbar")).toHaveCount(0);
      const before = await heightOf(card);

      release();

      await expect(card.getByRole("progressbar")).toBeVisible();
      expect(await heightOf(card)).toBe(before);
    });
  }
});

for (const { name, path } of [
  { name: "reading", path: "/materials/reading" },
  { name: "completed", path: "/materials/completed" },
]) {
  test.describe(`analytics of the ${name} list`, () => {
    test.beforeEach(async ({ page }) => {
      await mockApi(page);
      await page.goto(path);
    });

    test("the strip of a card opens its analytics", async ({ page }) => {
      const card = page.locator(".material").first();
      const strip = card.getByRole("button", { name: "Analytics" });
      const box = await strip.boundingBox();
      expect(box?.height).toBeGreaterThanOrEqual(MIN_TAP_PX - SUBPIXEL_TOLERANCE_PX);

      await strip.click();
      await expect(card.getByText(/^\s*Total duration/)).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(0);

      await strip.click();
      await expect(card.getByText(/^\s*Total duration/)).toBeHidden();
    });

    test("the strip opens from the keyboard", async ({ page }) => {
      const card = page.locator(".material").first();

      await card.getByRole("button", { name: "Analytics" }).focus();
      await page.keyboard.press("Enter");

      await expect(card.getByText(/^\s*Total duration/)).toBeVisible();
    });
  });
}
