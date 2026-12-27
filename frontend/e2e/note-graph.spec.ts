import { readFileSync } from "node:fs";

import { expect, type Locator, type Page, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { openRoute } from "./support/routes";

const GRAPH_URL = "**/api/v1/notes/graph*";
const NOTE_ID = "7e57da7a-0000-4000-8000-000000000001";
const NOTE_PATH = `/notes/${NOTE_ID}`;
const SWIPE_STEP_PX = 20;
const HOSTILE_NOTE = [
  '<img src=x onerror="window.hacked = true">',
  "<script>window.hacked = true</script>",
  "[a link](javascript:alert(1))",
  "**bold**",
].join(" ");

/** The policy of the site without the CDN origins and the inline scripts of older releases. */
const POLICY = readFileSync(
  new URL("../../deploy/nginx/conf.d/kunansy.ru.conf", import.meta.url),
  "utf8",
)
  .match(/Content-Security-Policy "(default-src 'self'[^"]*)"/)![1]!
  .replace(/ https:\/\/[^ ;]*(jsdelivr|cloudflare|bootstrapcdn|googleapis|gstatic)[^ ;]*/g, "")
  .replace("script-src 'self' 'unsafe-inline'", "script-src 'self'");

/** One note alone, so that a press is sure to reach it. */
async function openSingleNote(page: Page, content = "**Replication** keeps a copy") {
  // Without the animated moves the node is where the tooltip says at once.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await mockApi(page);
  let requests = 0;
  await page.route(GRAPH_URL, async (route) => {
    requests += 1;
    await route.fulfill({
      json: {
        graph: {
          nodes: [
            {
              note_id: NOTE_ID,
              material_id: NOTE_ID,
              material_title: "SICP",
              label: "Replication keeps a copy...",
              content,
              note_number: 7,
              links_count: 0,
              is_focus: false,
              is_other_material: false,
            },
          ],
          edges: [],
        },
        titles: {},
        material_id: null,
      },
    });
  });
  await openRoute(page, "notes-graph");
  return { requests: () => requests };
}

function tooltip(page: Page): Locator {
  return page.locator(".note-graph__tooltip");
}

function noteLink(page: Page): Locator {
  return page.getByRole("list", { name: "Notes of the graph" }).getByRole("link");
}

/** Where the node is on the screen: the tooltip of the focused note is told its place. */
async function nodePoint(page: Page): Promise<{ x: number; y: number }> {
  await page.locator(".note-graph__frame").scrollIntoViewIfNeeded();
  await noteLink(page).focus();
  const place = await tooltip(page).evaluate((element: HTMLElement) => ({
    x: parseFloat(element.style.getPropertyValue("--node-x")),
    y: parseFloat(element.style.getPropertyValue("--node-y")),
  }));
  await noteLink(page).blur();
  await expect(tooltip(page)).toHaveCount(0);
  const box = (await page.locator(".note-graph__canvas").boundingBox())!;
  return { x: box.x + place.x, y: box.y + place.y };
}

/** Not `Input.synthesizeScrollGesture`: on Linux it sends no `touchmove` and scrolls no page. */
async function swipeUp(page: Page, { x, y }: { x: number; y: number }, distance: number) {
  const client = await page.context().newCDPSession(page);
  const send = (
    type: "touchStart" | "touchMove" | "touchEnd",
    touchPoints: { x: number; y: number }[],
  ) => client.send("Input.dispatchTouchEvent", { type, touchPoints });

  await send("touchStart", [{ x, y }]);
  for (let moved = SWIPE_STEP_PX; moved <= distance; moved += SWIPE_STEP_PX) {
    await send("touchMove", [{ x, y: y - moved }]);
  }
  await send("touchEnd", []);
}

/** The colour the layer has at a point of the screen. */
function readPixel(layer: SVGElement | HTMLElement, { x, y }: { x: number; y: number }): string {
  const canvas = layer as unknown as HTMLCanvasElement;
  const box = canvas.getBoundingClientRect();
  const scale = canvas.width / box.width;
  const context = canvas.getContext("2d")!;
  return Array.from(
    context.getImageData((x - box.x) * scale, (y - box.y) * scale, 1, 1).data,
  ).join();
}

test.describe("notes graph", () => {
  test("shows a note under the mouse and opens it on a click", async ({ page, hasTouch }) => {
    test.skip(hasTouch, "a finger does not hover");
    await openSingleNote(page);
    const { x, y } = await nodePoint(page);

    await page.mouse.move(x, y, { steps: 3 });
    await expect(tooltip(page).locator("strong")).toHaveText("Replication");
    await page.mouse.move(5, 5);
    await expect(tooltip(page)).toHaveCount(0);

    await page.mouse.click(x, y);
    await expect(page).toHaveURL(NOTE_PATH);
  });

  test("shows a note on the first tap and opens it on the second", async ({ page, hasTouch }) => {
    test.skip(!hasTouch, "needs a touch screen");
    await openSingleNote(page);
    const { x, y } = await nodePoint(page);

    await page.touchscreen.tap(x, y);
    await expect(tooltip(page).getByRole("link", { name: "Open the note" })).toBeVisible();
    await expect(page).toHaveURL("/notes/graph");

    await page.touchscreen.tap(x, y);
    await expect(page).toHaveURL(NOTE_PATH);
  });

  test("lets a finger scroll the page over the graph", async ({ page, hasTouch, browserName }) => {
    test.skip(!hasTouch || browserName !== "chromium", "only Chromium can be sent a real swipe");
    await openSingleNote(page);
    const { x, y } = await nodePoint(page);
    const scrolled = () => page.evaluate(() => window.scrollY);
    await page.evaluate(() => {
      document.body.style.paddingBottom = "200vh";
      window.scrollTo(0, 0);
    });

    await swipeUp(page, { x, y: y + 100 }, 300);

    await expect.poll(scrolled).toBeGreaterThan(200);
    await expect(tooltip(page)).toHaveCount(0);
  });

  test("leaves the touch scroll of its canvas to the page", async ({ page }) => {
    await openSingleNote(page);

    const actions = await page
      .locator(".note-graph__canvas canvas")
      .evaluateAll((layers) => layers.map((layer) => getComputedStyle(layer).touchAction));

    expect(new Set(actions)).toEqual(new Set(["pan-x pan-y"]));
  });

  test("shows and opens the notes with the keyboard", async ({ page }) => {
    await openSingleNote(page);
    const link = noteLink(page);

    await link.focus();
    await expect(tooltip(page)).toContainText("Replication keeps a copy");
    await page.keyboard.press("Escape");
    await expect(tooltip(page)).toHaveCount(0);

    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(NOTE_PATH);
  });

  test("runs nothing that a note holds", async ({ page }) => {
    await openSingleNote(page, HOSTILE_NOTE);

    await noteLink(page).focus();

    await expect(tooltip(page).locator("strong")).toHaveText("bold");
    await expect(tooltip(page).locator("img, script, [href^='javascript']")).toHaveCount(0);
    expect(await page.evaluate(() => "hacked" in window)).toBe(false);
  });

  test("takes the colours of the new theme without a new request", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    const { requests } = await openSingleNote(page);
    const canvas = page.locator(".note-graph__canvas");
    const { x, y } = await nodePoint(page);
    const nodeColor = () => canvas.locator("canvas").last().evaluate(readPixel, { x, y });
    const light = await nodeColor();
    expect(light.endsWith(",255")).toBe(true);
    await canvas.evaluate((element) => element.setAttribute("data-marked", "true"));

    await page.emulateMedia({ colorScheme: "dark" });

    await expect.poll(nodeColor).not.toBe(light);
    await expect(canvas).toHaveAttribute("data-marked", "true");
    expect(requests()).toBe(1);
  });

  test("works under a policy without inline scripts and other origins", async ({ page }) => {
    expect(POLICY).toContain("script-src 'self';");
    expect(POLICY).toContain("font-src 'self';");
    const refused: string[] = [];
    page.on("console", (message) => {
      if (/content.security.policy/i.test(message.text())) {
        refused.push(message.text());
      }
    });
    await page.route("**/notes/graph", async (route) => {
      const response = await route.fetch();
      const headers = { ...response.headers(), "content-security-policy": POLICY };
      await route.fulfill({ response, headers });
    });
    await openSingleNote(page);
    await noteLink(page).focus();

    await expect(tooltip(page)).toContainText("Replication keeps a copy");
    expect(refused).toEqual([]);

    // The policy is in force: a script in the page is refused.
    await page.evaluate(() => {
      const script = document.createElement("script");
      script.textContent = "window.hacked = true";
      document.head.append(script);
    });
    await expect.poll(() => refused.length).toBeGreaterThan(0);
  });
});
