import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { mockApi, mockUuid } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";

const THEMES = ["light", "dark"] as const;

async function contrastFailures(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
  return results.violations
    .flatMap((violation) => violation.nodes)
    .map((node) => `${node.target.join(" ")}: ${node.failureSummary ?? ""}`);
}

test.describe("colour contrast", () => {
  for (const theme of THEMES) {
    for (const route of APP_ROUTES) {
      test(`${route.name} ${theme}`, async ({ page }) => {
        // An item that is still fading in has less contrast than its colours give.
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await mockApi(page);
        await page.goto(route.path);
        await page.waitForLoadState("networkidle");

        expect(await contrastFailures(page)).toEqual([]);
      });
    }

    test(`notes-add with the created note ${theme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await mockApi(page);
      await page.goto(`/notes/add?material_id=${mockUuid("material", 0)}`);
      await page.getByLabel("Content").fill("A thought worth keeping");
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await expect(
        page.locator(".add-note-alert").getByRole("button", { name: "Actions" }),
      ).toBeVisible();

      expect(await contrastFailures(page)).toEqual([]);
    });

    for (const { name, path } of [
      { name: "materials-reading", path: "/materials/reading" },
      { name: "materials-completed", path: "/materials/completed" },
    ]) {
      test(`${name} with open analytics ${theme}`, async ({ page }) => {
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await mockApi(page);
        await page.goto(path);
        const card = page.locator(".material").first();
        await card.getByRole("button", { name: "Analytics" }).click();
        await expect(card.getByText(/^\s*Total duration/)).toBeVisible();

        expect(await contrastFailures(page)).toEqual([]);
      });
    }
  }
});
