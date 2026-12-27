import { expect, test, type Page } from "@playwright/test";

import { mockApi, mockUuid } from "./support/mockApi";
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

const CHAPTERS_PATH = `/notes?material_id=${mockUuid("material", 0)}`;
const WIDE_SCREEN_PX = 1024;

test("the chapters stand beside the notes on a wide screen and stay there on scroll", async ({
  page,
}) => {
  test.skip((page.viewportSize()?.width ?? 0) < WIDE_SCREEN_PX, "the chapters are collapsed");
  await openRoute(page, CHAPTERS_PATH);
  const nav = page.getByRole("navigation", { name: "Chapters" });

  await expect(nav.getByRole("link").first()).toBeVisible();
  await page.locator("div.note").last().scrollIntoViewIfNeeded();

  await expect(nav).toBeInViewport({ ratio: 1 });
  const navBox = await nav.boundingBox();
  const noteBox = await page.locator("div.note").last().boundingBox();
  expect((navBox?.x ?? 0) + (navBox?.width ?? 0)).toBeLessThanOrEqual(noteBox?.x ?? 0);
});

test("the chapters open and close on a narrow screen", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) >= WIDE_SCREEN_PX, "the chapters are a panel");
  await openRoute(page, CHAPTERS_PATH);
  const nav = page.getByRole("navigation", { name: "Chapters" });
  const toggle = nav.getByRole("button");
  await expect(nav.getByRole("link")).toHaveCount(0);

  await toggle.click();
  await nav.getByRole("link").nth(1).click();

  await expect(page).toHaveURL(/chapter=/);
  await expect(nav.getByRole("link")).toHaveCount(0);
  await expect(toggle).toBeFocused();
});

test("a picked chapter brings the start of the notes back into sight", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openRoute(page, CHAPTERS_PATH);
  const nav = page.getByRole("navigation", { name: "Chapters" });
  if ((page.viewportSize()?.width ?? 0) < WIDE_SCREEN_PX) {
    await nav.getByRole("button").click();
  }
  await page.evaluate(() => {
    window.scrollTo(0, document.documentElement.scrollHeight);
  });

  // A pointer click would scroll the page to the link first.
  await nav.getByRole("link").nth(1).dispatchEvent("click");

  await expect(page).toHaveURL(/chapter=/);
  const { navTop, headerBottom } = await nav.evaluate((element) => {
    const header = document.querySelector("header");
    return {
      navTop: element.getBoundingClientRect().top,
      headerBottom: header?.getBoundingClientRect().bottom ?? 0,
    };
  });
  expect(navTop).toBeGreaterThanOrEqual(Math.max(0, headerBottom));
  expect(navTop).toBeLessThan(page.viewportSize()?.height ?? 0);
});
