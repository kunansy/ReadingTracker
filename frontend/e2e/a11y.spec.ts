import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";

const THEMES = ["light", "dark"] as const;
// One desktop and one phone: contrast depends on the theme, not on the viewport width.
const PROJECTS = ["mac-4k-default", "iphone-portrait"];

test.describe("colour contrast", () => {
  for (const theme of THEMES) {
    for (const route of APP_ROUTES) {
      test(`${route.name} ${theme}`, async ({ page }, testInfo) => {
        test.skip(!PROJECTS.includes(testInfo.project.name), "target screens only");
        // An item that is still fading in has less contrast than its colours give.
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await mockApi(page);
        await page.goto(route.path);
        await page.waitForLoadState("networkidle");

        const results = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();

        const failures = results.violations
          .flatMap((violation) => violation.nodes)
          .map((node) => `${node.target.join(" ")}: ${node.failureSummary ?? ""}`);
        expect(failures).toEqual([]);
      });
    }
  }
});
