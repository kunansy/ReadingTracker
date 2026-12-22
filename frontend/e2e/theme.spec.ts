import { expect, type Page, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";

const LIGHT_SURFACE = "rgb(255, 255, 255)";
const DARK_SURFACE = "rgb(18, 20, 22)";
const STORAGE_KEY = "theme";

function pageBackground(page: Page): Promise<string> {
  return page.evaluate(() => getComputedStyle(document.body).backgroundColor);
}

async function openSettings(page: Page): Promise<void> {
  await mockApi(page);
  await page.goto("/system/settings");
  await expect(page.getByRole("group", { name: "Theme" })).toBeVisible();
}

test.describe("theme", () => {
  test("follows a light device by default", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await openSettings(page);

    await expect(page.getByRole("radio", { name: "System" })).toBeChecked();
    expect(await pageBackground(page)).toBe(LIGHT_SURFACE);
  });

  test("follows a dark device by default and a change of the device setting", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await openSettings(page);

    expect(await pageBackground(page)).toBe(DARK_SURFACE);
    await expect(page.getByRole("main").getByRole("status")).toHaveText(
      "Follows the device setting, now dark.",
    );

    await page.emulateMedia({ colorScheme: "light" });

    await expect(page.getByRole("main").getByRole("status")).toHaveText(
      "Follows the device setting, now light.",
    );
    expect(await pageBackground(page)).toBe(LIGHT_SURFACE);
  });

  test("keeps the chosen dark theme after a reload on a light device", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await openSettings(page);

    await page.getByRole("radio", { name: "Dark" }).check({ force: true });

    expect(await pageBackground(page)).toBe(DARK_SURFACE);

    await page.reload();

    await expect(page.getByRole("radio", { name: "Dark" })).toBeChecked();
    expect(await pageBackground(page)).toBe(DARK_SURFACE);
  });

  test("the chosen light theme wins over a dark device", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await openSettings(page);

    await page.getByRole("radio", { name: "Light" }).check({ force: true });

    expect(await pageBackground(page)).toBe(LIGHT_SURFACE);
  });

  test("going back to the system theme follows the device again", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await openSettings(page);
    await page.getByRole("radio", { name: "Light" }).check({ force: true });

    await page.getByRole("radio", { name: "System" }).check({ force: true });

    expect(await pageBackground(page)).toBe(DARK_SURFACE);
  });

  test("applies a stored theme before the application script runs", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await page.addInitScript((key) => {
      localStorage.setItem(key, "dark");
    }, STORAGE_KEY);
    // Without the bundle only the blocking script of index.html can set the theme.
    await page.route("**/assets/*.js", (route) => route.abort());

    await page.goto("/login");

    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    expect(await pageBackground(page)).toBe(DARK_SURFACE);
  });

  test("paints the browser chrome in the colour of the header", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await openSettings(page);
    const themeColors = () =>
      page
        .locator('meta[name="theme-color"]')
        .evaluateAll((metas) => metas.map((meta) => (meta as HTMLMetaElement).content));

    expect(await themeColors()).toEqual(["#000000", "#1c1f22"]);

    await page.getByRole("radio", { name: "Dark" }).check({ force: true });

    expect(await themeColors()).toEqual(["#1c1f22", "#1c1f22"]);
  });

  test("another tab picks up the change", async ({ page, context }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await openSettings(page);
    const other = await context.newPage();
    await other.emulateMedia({ colorScheme: "light" });
    await openSettings(other);

    await page.getByRole("radio", { name: "Dark" }).check({ force: true });

    await expect(other.getByRole("radio", { name: "Dark" })).toBeChecked();
    await expect(other.locator("html")).toHaveAttribute("data-theme", "dark");
  });

  test("charts change colours with the theme without asking the server again", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await mockApi(page);
    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/system/analytics/")) requests.push(request.url());
    });
    await page.goto("/system");
    const bar = page.locator("path.chart-bar").first();
    await expect(bar).toBeVisible();
    const fill = () => bar.evaluate((element) => getComputedStyle(element).fill);
    const darkFill = await fill();
    const asked = requests.length;

    await page.emulateMedia({ colorScheme: "light" });

    await expect.poll(fill).not.toBe(darkFill);
    expect(requests).toHaveLength(asked);
  });
});
