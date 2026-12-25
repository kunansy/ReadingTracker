import { expect, test, type Page } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { APP_ROUTES } from "./support/routes";
import { MIN_TAP_PX, SUBPIXEL_TOLERANCE_PX } from "./support/tapTarget";

const MIN_INPUT_FONT_PX = 16;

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
        ".material-card__link",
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
            text: el.textContent.trim().slice(0, 40) || el.getAttribute("placeholder") || "",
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
  // One load serves all the checks: they only read the page, and loading it is the slow part.
  test(`${route.name} fits the screen`, async ({ page }, testInfo) => {
    await openRoute(page, route.path);

    await test.step("has no horizontal scroll", async () => {
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );

      expect.soft(overflow, "horizontal overflow, px").toBeLessThanOrEqual(0);
    });

    await test.step("keeps form controls at a size iOS does not zoom into", async () => {
      const sizes = await page.evaluate(() =>
        Array.from(document.querySelectorAll("input:not([type=hidden]), textarea, select"))
          .filter((el) => el.getClientRects().length > 0)
          .map((el) => parseFloat(getComputedStyle(el).fontSize)),
      );

      for (const size of sizes) {
        expect.soft(size, "form control font size, px").toBeGreaterThanOrEqual(MIN_INPUT_FONT_PX);
      }
    });

    if (testInfo.project.use.hasTouch) {
      await test.step("has touch targets of at least 44px", async () => {
        expect.soft(await findSmallTargets(page), "small touch targets").toEqual([]);
      });
    }
  });
}

const MATERIAL_LISTS = [
  "/materials/queue",
  "/materials/reading",
  "/materials/completed",
  "/materials/repeat",
  "/materials/rereading",
];

interface ActionGap {
  gap: number;
  padding: number;
}

/** The space under the last button of every card that has one, next to the card's own padding. */
function findActionGaps(page: Page): Promise<ActionGap[]> {
  return page.evaluate(() => {
    const gaps: ActionGap[] = [];
    for (const card of document.querySelectorAll<HTMLElement>("main .material, main div.repeat")) {
      const action = Array.from(card.querySelectorAll<HTMLElement>(".submit-button")).at(-1);
      if (!action) {
        continue;
      }
      const style = getComputedStyle(card);
      const inner = card.getBoundingClientRect().bottom - parseFloat(style.borderBottomWidth);
      gaps.push({
        gap: inner - action.getBoundingClientRect().bottom,
        padding: parseFloat(style.paddingBottom),
      });
    }
    return gaps;
  });
}

for (const path of MATERIAL_LISTS) {
  test(`${path} leaves only the card padding under the action`, async ({ page }) => {
    await openRoute(page, path);

    const gaps = await findActionGaps(page);

    expect(gaps.length).toBeGreaterThan(0);
    for (const { gap, padding } of gaps) {
      expect.soft(gap, "space under the action, px").toBeLessThanOrEqual(padding + 1);
    }
  });
}

test("the chapter groups of the notes menu stand one under another", async ({ page }) => {
  await openRoute(page, "/notes");
  await page.locator("summary", { hasText: "Menu" }).click();

  const groups = await page.locator(".menu-items > div").evaluateAll((elements) =>
    elements.map((element) => {
      const { top, bottom } = element.getBoundingClientRect();
      return { top, bottom };
    }),
  );

  expect(groups.length).toBeGreaterThan(1);
  for (const [index, group] of groups.slice(1).entries()) {
    expect
      .soft(group.top, "top of a group, px")
      .toBeGreaterThanOrEqual((groups[index]?.bottom ?? 0) - SUBPIXEL_TOLERANCE_PX);
  }
});
