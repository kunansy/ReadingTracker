import { mkdirSync } from "node:fs";
import { join } from "node:path";

import { test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { openRoute, ROUTE_NAMES } from "./support/routes";

// playwright.config.ts leaves this file out unless SCREENSHOT_DIR is set.
const outputDir = process.env.SCREENSHOT_DIR ?? "";
const THEMES = ["light", "dark"] as const;

test.describe("screenshots", () => {
  for (const theme of THEMES) {
    for (const route of ROUTE_NAMES) {
      test(`${route} ${theme}`, async ({ page }, testInfo) => {
        // Nothing is still fading in or counting up when the page is shot.
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await mockApi(page);
        await openRoute(page, route);

        const dir = join(outputDir, testInfo.project.name, theme);
        mkdirSync(dir, { recursive: true });
        await page.screenshot({ path: join(dir, `${route}.png`), fullPage: true });
      });
    }
  }
});
