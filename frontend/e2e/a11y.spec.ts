import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";

const THEMES = ["light", "dark"] as const;

test.describe("colour contrast", () => {
  for (const theme of THEMES) {
    for (const route of APP_ROUTES) {
      test(`${route.name} ${theme}`, async ({ page }) => {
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
