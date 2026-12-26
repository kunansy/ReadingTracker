import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { mockApi, mockUuid, NOTE_SOURCE } from "./support/mockApi";

const NOTE_ID = mockUuid("note", 0);
const THEMES = ["light", "dark"] as const;
const PAGES = [
  { name: "note", path: `/notes/${NOTE_ID}` },
  { name: "search", path: "/notes" },
  { name: "cards", path: "/cards" },
  { name: "card form", path: "/cards/add" },
];

for (const theme of THEMES) {
  for (const { name, path } of PAGES) {
    test(`the ${name} page shows a formatted note, ${theme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await mockApi(page, [NOTE_SOURCE]);
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      for (const summary of await page.locator("details.answer > summary").all()) {
        await summary.click();
      }

      const content = page.locator(".note-content:has(blockquote)").first();
      await expect(content.locator("strong").first()).toHaveText("«Replication»");
      await expect(content).toContainText("keeps a copy → on several machines, see vector<int>");
      await expect(content).toContainText("$a_1 * b_2 * c$");
      await expect(content.locator("sup")).toHaveText("2");
      await expect(content.locator("blockquote").first()).toContainText(
        "Пора, красавица, «проснись»",
      );
      await expect(content.locator("pre code")).toContainText(
        '-> str:\n    return "a" if position ^ 2',
      );
      await expect(content).toContainText(String.raw`\int_0^\infty e^{-x} dx`);

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow, "horizontal overflow, px").toBeLessThanOrEqual(0);

      const { violations } = await new AxeBuilder({ page }).include(".note-content").analyze();
      expect(violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html ?? ""}`)).toEqual([]);
    });
  }
}

test("the edit form shows and sends the source of the note", async ({ page }) => {
  await mockApi(page, [NOTE_SOURCE]);
  await page.goto(`/notes/${NOTE_ID}/update`);
  await expect(page.getByLabel("Content")).toHaveValue(NOTE_SOURCE);

  const saved = page.waitForRequest((request) => request.method() === "PATCH");
  await page.getByRole("button", { name: "Save" }).click();

  expect((await saved).postDataJSON()).toMatchObject({ content: NOTE_SOURCE });
});
