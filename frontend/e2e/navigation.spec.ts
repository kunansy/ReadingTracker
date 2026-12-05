import { expect, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";

test.describe("phone navigation", () => {
  test.skip(({ isMobile }) => !isMobile, "phone projects only");

  test("opens a section from the hamburger menu without reloading the page", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await page.evaluate(() => {
      (window as Window & { stayedLoaded?: boolean }).stayedLoaded = true;
    });

    await page.getByRole("button", { name: "Open menu" }).click();
    await page.getByRole("link", { name: "Notes", exact: true }).click();

    await expect(page).toHaveURL(/\/notes$/);
    await expect(page.getByRole("button", { name: "Open menu" })).toBeVisible();
    expect(
      await page.evaluate(() => (window as Window & { stayedLoaded?: boolean }).stayedLoaded),
    ).toBe(true);
  });

  test("hides the desktop navigation bar", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");

    await expect(page.locator(".navbar")).toBeHidden();
  });
});

test.describe("desktop navigation", () => {
  test.skip(({ isMobile, viewport }) => isMobile || (viewport?.width ?? 0) < 1024, "desktop only");

  test("shows the full navigation bar and no hamburger", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");

    await expect(page.locator(".navbar")).toBeVisible();
    await expect(page.locator(".mobileNav")).toBeHidden();
  });
});
