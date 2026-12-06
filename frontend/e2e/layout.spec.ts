import { expect, test, type Page } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";

const MIN_TAP_PX = 44;
const MIN_INPUT_FONT_PX = 16;
const SUBPIXEL_TOLERANCE_PX = 0.5;

interface SmallTarget {
  tag: string;
  text: string;
  width: number;
  height: number;
}

async function openRoute(page: Page, path: string): Promise<void> {
  await mockApi(page);
  await page.goto(path);
  await page.waitForLoadState("networkidle");
}

/** Standalone controls only: links inside running text are exempt, as in WCAG 2.5.8. */
function findSmallTargets(page: Page): Promise<SmallTarget[]> {
  return page.evaluate(
    ({ minTap, tolerance }) => {
      const selector = [
        "button",
        "summary",
        "select",
        "textarea",
        "input:not([type=hidden])",
        "nav a",
        ".combobox__option",
      ].join(",");
      const small: SmallTarget[] = [];
      for (const el of document.querySelectorAll<HTMLElement>(selector)) {
        const box = el.getBoundingClientRect();
        if (box.width === 0 || box.height === 0 || !el.checkVisibility()) {
          continue;
        }
        const isToggle = el instanceof HTMLInputElement && ["checkbox", "radio"].includes(el.type);
        // A checkbox is tapped through its label row, which is what has to be tall enough.
        const hit = isToggle ? (el.closest("label, .outlined-checkbox") ?? el) : el;
        const hitBox = hit.getBoundingClientRect();
        if (
          hitBox.height + tolerance < minTap ||
          (!isToggle && hitBox.width + tolerance < minTap)
        ) {
          small.push({
            tag: el.tagName.toLowerCase(),
            text:
              (el.textContent ?? "").trim().slice(0, 40) || el.getAttribute("placeholder") || "",
            width: Math.round(hitBox.width),
            height: Math.round(hitBox.height),
          });
        }
      }
      return small;
    },
    { minTap: MIN_TAP_PX, tolerance: SUBPIXEL_TOLERANCE_PX },
  );
}

for (const route of APP_ROUTES) {
  test.describe(route.name, () => {
    test("has no horizontal scroll", async ({ page }) => {
      await openRoute(page, route.path);

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );

      expect(overflow).toBeLessThanOrEqual(0);
    });

    test("keeps form controls at a size iOS does not zoom into", async ({ page }) => {
      await openRoute(page, route.path);

      const sizes = await page.evaluate(() =>
        Array.from(document.querySelectorAll("input:not([type=hidden]), textarea, select"))
          .filter((el) => el.getClientRects().length > 0)
          .map((el) => parseFloat(getComputedStyle(el).fontSize)),
      );

      for (const size of sizes) {
        expect(size).toBeGreaterThanOrEqual(MIN_INPUT_FONT_PX);
      }
    });

    test("has touch targets of at least 44px", async ({ page }, testInfo) => {
      test.skip(!testInfo.project.use.hasTouch, "touch projects only");
      await openRoute(page, route.path);

      expect(await findSmallTargets(page)).toEqual([]);
    });
  });
}
