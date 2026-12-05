import { mkdirSync } from "node:fs";
import { join } from "node:path";

import { test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";

const outputDir = process.env.SCREENSHOT_DIR;

test.describe("screenshots", () => {
  test.skip(!outputDir, "set SCREENSHOT_DIR to capture full-page screenshots");

  for (const route of APP_ROUTES) {
    test(route.name, async ({ page }, testInfo) => {
      await mockApi(page);
      await page.goto(route.path);
      await page.waitForLoadState("networkidle");

      const dir = join(outputDir ?? "", testInfo.project.name);
      mkdirSync(dir, { recursive: true });
      await page.screenshot({ path: join(dir, `${route.name}.png`), fullPage: true });
    });
  }
});
