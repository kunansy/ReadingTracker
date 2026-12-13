import { mkdirSync } from "node:fs";
import { join } from "node:path";

import { test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";

const outputDir = process.env.SCREENSHOT_DIR;
const THEMES = ["light", "dark"] as const;

test.describe("screenshots", () => {
  test.skip(!outputDir, "set SCREENSHOT_DIR to capture full-page screenshots");

  for (const theme of THEMES) {
    for (const route of APP_ROUTES) {
      test(`${route.name} ${theme}`, async ({ page }, testInfo) => {
        await page.emulateMedia({ colorScheme: theme });
        await mockApi(page);
        await page.goto(route.path);
        await page.waitForLoadState("networkidle");

        const dir = join(outputDir ?? "", testInfo.project.name, theme);
        mkdirSync(dir, { recursive: true });
        await page.screenshot({ path: join(dir, `${route.name}.png`), fullPage: true });
      });
    }
  }
});
