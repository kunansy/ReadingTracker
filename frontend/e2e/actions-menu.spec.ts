import { expect, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";

test.describe("item actions menu", () => {
  // Playwright scrolls to a button that is still moving, and a scroll closes the menu.
  test.beforeEach(({ page }) => page.emulateMedia({ reducedMotion: "reduce" }));

  test("opens from the actions button, stays inside the viewport and runs the action", async ({
    page,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    // A font that arrives later moves the text, and the scroll that follows closes the menu.
    await page.evaluate(() => document.fonts.ready);

    await page.getByRole("button", { name: "Actions" }).first().click();
    const menu = page.getByRole("menu");
    await expect(menu).toBeVisible();

    const box = await menu.boundingBox();
    const viewport = page.viewportSize();
    expect(box).not.toBeNull();
    expect(viewport).not.toBeNull();
    if (box && viewport) {
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(viewport.width);
      expect(box.y + box.height).toBeLessThanOrEqual(viewport.height);
    }

    await menu.getByRole("menuitem", { name: "Open notes" }).click();

    await expect(page).toHaveURL(/\/notes\?material_id=/);
    await expect(page.getByRole("menu")).toBeHidden();
  });

  test("opens as a bottom sheet on a touch screen", async ({ page, isMobile }) => {
    test.skip(!isMobile, "phone projects only");
    await mockApi(page);
    await page.goto("/notes");

    await page.getByRole("button", { name: "Actions" }).first().click();

    const box = await page.getByRole("menu").boundingBox();
    const viewport = page.viewportSize();
    expect(box && viewport && Math.round(box.y + box.height)).toBe(viewport?.height);
    expect(box?.x).toBe(0);
  });

  test("closes on Escape", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await page.getByRole("button", { name: "Actions" }).first().click();

    await page.keyboard.press("Escape");

    await expect(page.getByRole("menu")).toBeHidden();
  });
});
