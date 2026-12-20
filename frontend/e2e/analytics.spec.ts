import { expect, type Page, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";

const ANALYTICS = "/api/v1/system/analytics/";
const HALF_PIXEL = 0.5;

/** The analytics endpoints asked for since the page was opened, without the overview. */
function watchCharts(page: Page): string[] {
  const asked: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith(ANALYTICS) && !pathname.endsWith("/overview")) {
      asked.push(pathname.slice(ANALYTICS.length));
    }
  });
  return asked;
}

interface Middles {
  bars: number[];
  labels: number[];
}

/**
 * Screen x of the middle of every bar and of the anchor of every date under them.
 * The anchor, not the middle of the text box: the ink of a "J" hangs to the left of its box.
 */
function barAndLabelMiddles(page: Page): Promise<Middles> {
  return page.evaluate(() => {
    const bars = [...document.querySelectorAll("rect.chart-hit")].map((bar) => {
      const box = bar.getBoundingClientRect();
      return box.left + box.width / 2;
    });
    const labels = [
      ...document.querySelectorAll<SVGTextElement>('text.chart-tick[text-anchor="middle"]'),
    ].map((label) => {
      const anchor = new DOMPoint(label.x.baseVal[0]?.value ?? 0, 0);
      return anchor.matrixTransform(label.getScreenCTM() ?? new DOMMatrix()).x;
    });
    return { bars, labels };
  });
}

test.describe("analytics", () => {
  test("asks for the chart on screen and the ones next to it, each of them once", async ({
    page,
  }) => {
    await mockApi(page);
    const asked = watchCharts(page);
    const atStart = ["trend", "total-read", "activity-calendar"];

    await page.goto("/system");
    await expect(page.locator("path.chart-bar").first()).toBeVisible();
    await expect.poll(() => asked).toEqual(atStart);

    await page.getByRole("button", { name: "Next chart" }).click();
    await expect(page.locator("polyline.chart-line").first()).toBeVisible();
    await expect(page).toHaveURL(/chart=total-read/);
    await expect.poll(() => asked).toEqual(atStart);

    // The progress of a material waits for the material: it is asked for when it is opened.
    await page.getByRole("button", { name: "Next chart" }).click();
    await expect(page).toHaveURL(/chart=reading-progress/);
    await expect.poll(() => asked).toEqual([...atStart, "reading-progress"]);

    await page.getByRole("button", { name: "Previous chart" }).click();
    await expect(page.locator("polyline.chart-line").first()).toBeVisible();
    await expect.poll(() => asked).toEqual([...atStart, "reading-progress"]);
  });

  for (const lastDays of [7, 30, 90, 365]) {
    test(`every date stands under its own bar over ${lastDays} days`, async ({ page }) => {
      await mockApi(page);
      await page.goto(`/system?last_days=${lastDays}`);
      await expect(page.locator("rect.chart-hit").first()).toBeVisible();

      const { bars, labels } = await barAndLabelMiddles(page);

      expect(labels.length).toBeGreaterThan(1);
      for (const label of labels) {
        const nearest = Math.min(...bars.map((bar) => Math.abs(bar - label)));
        expect(nearest).toBeLessThanOrEqual(HALF_PIXEL);
      }
      expect(Math.abs((labels.at(-1) ?? 0) - (bars.at(-1) ?? 0))).toBeLessThanOrEqual(HALF_PIXEL);
    });
  }

  test("a chart opened by its address shows its own panel", async ({ page }) => {
    await mockApi(page);
    const asked = watchCharts(page);

    await page.goto("/system?chart=almost-outlined");

    const link = page
      .getByRole("tabpanel", { name: "Almost outlined" })
      .getByRole("link", { name: "Add a note" })
      .first();
    await link.scrollIntoViewIfNeeded();
    // The track holds every panel side by side: the one of the address is the one on screen.
    await expect(link).toBeInViewport({ ratio: 1 });
    await expect.poll(() => asked).toEqual(["outline-candidates", "trend", "note-density"]);
    await expect(page.getByRole("group", { name: "Period" })).toBeHidden();
  });

  test("a tapped bar keeps its tooltip after the finger is lifted", async ({ page, isMobile }) => {
    test.skip(!isMobile, "touch screens only");
    await mockApi(page);
    await page.goto("/system?last_days=7");
    const bar = page.locator("rect.chart-hit").nth(3);
    await bar.scrollIntoViewIfNeeded();

    await bar.tap();

    await expect(page.locator(".chart-tooltip")).toBeVisible();
  });

  test("a swipe flips to the next chart", async ({ page, isMobile }) => {
    test.skip(!isMobile, "touch screens only");
    await mockApi(page);
    await page.goto("/system");
    const track = page.locator(".carousel__track");
    await expect(page.locator("path.chart-bar").first()).toBeVisible();

    await track.dispatchEvent("touchstart");
    await track.evaluate((element) => {
      element.scrollTo({ left: element.clientWidth, behavior: "instant" });
    });

    await expect(page).toHaveURL(/chart=total-read/);
    await expect(page.locator(".chart-tooltip")).toBeHidden();
    await expect(page.getByRole("tab", { selected: true })).toHaveAccessibleName(
      "Total read by type",
    );
  });
});
