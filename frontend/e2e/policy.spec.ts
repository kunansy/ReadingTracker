import { expect, type Page, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { openRoute, ROUTE_NAMES } from "./support/routes";

const VIEWPORT_WIDTH = 1920;

test.skip(
  ({ viewport }) => viewport?.width !== VIEWPORT_WIDTH,
  "the policy does not depend on the viewport",
);

/** What the policy of nginx, which the preview server sends too, refuses on the page. */
async function recordViolations(page: Page): Promise<() => Promise<string[]>> {
  await page.addInitScript(() => {
    const violations: string[] = [];
    Object.assign(window, { violations });
    document.addEventListener("securitypolicyviolation", (event) => {
      violations.push(`${event.effectiveDirective} ${event.blockedURI}`);
    });
  });
  return () => page.evaluate(() => (window as unknown as { violations: string[] }).violations);
}

test.describe("content security policy", () => {
  for (const name of ROUTE_NAMES) {
    test(`${name} needs nothing it refuses`, async ({ page }) => {
      const violations = await recordViolations(page);
      await mockApi(page);

      await openRoute(page, name);

      expect(await violations()).toEqual([]);
    });
  }

  test("refuses an inline script", async ({ page }) => {
    const violations = await recordViolations(page);
    await mockApi(page);
    await openRoute(page, "notes-search");

    await page.evaluate(() => {
      const script = document.createElement("script");
      script.textContent = "window.hacked = true";
      document.head.append(script);
    });

    await expect.poll(violations).toEqual(["script-src-elem inline"]);
    expect(await page.evaluate(() => "hacked" in window)).toBe(false);
  });
});
