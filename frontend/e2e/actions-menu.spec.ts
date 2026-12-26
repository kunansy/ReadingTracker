import { expect, test, type Locator, type Page } from "@playwright/test";

import { mockApi, mockUuid } from "./support/mockApi";

const MATERIAL_ID = mockUuid("material", 0);
const NOTE_ID = mockUuid("note", 0);

/** Adds a note and returns the alert that reports it. */
async function addNote(page: Page): Promise<Locator> {
  await page.goto(`/notes/add?material_id=${MATERIAL_ID}`);
  await page.evaluate(() => document.fonts.ready);
  await page.getByLabel("Content").fill("A thought worth keeping");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  const alert = page.locator(".add-note-alert", { hasText: `Note '${NOTE_ID}' created` });
  await expect(alert).toBeVisible();
  await expect(page.getByLabel("Content")).toHaveValue("");
  return alert;
}

/** Scrolls to the element and lets the scroll event pass: it would close a menu opened after it. */
async function settleOn(page: Page, target: Locator): Promise<void> {
  await target.scrollIntoViewIfNeeded();
  await page.evaluate(
    () =>
      new Promise<void>((resolve) => {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            resolve();
          });
        });
      }),
  );
}

test.describe("item actions menu", () => {
  // Playwright scrolls to a button that is still moving, and a scroll closes the menu.
  test.beforeEach(({ page }) => page.emulateMedia({ reducedMotion: "reduce" }));

  test("opens from the actions button, stays inside the viewport and runs the action", async ({
    page,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    // A font that arrives later moves the text, and the scroll that follows closes the menu.
    await page.evaluate(() => document.fonts.ready);

    await page.getByRole("button", { name: "Actions" }).first().click();
    const menu = page.getByRole("menu");
    await expect(menu).toBeVisible();

    const box = await menu.boundingBox();
    const viewport = page.viewportSize();
    expect(box).not.toBeNull();
    expect(viewport).not.toBeNull();
    if (box && viewport) {
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(viewport.width);
      expect(box.y + box.height).toBeLessThanOrEqual(viewport.height);
    }

    await menu.getByRole("menuitem", { name: "Open notes" }).click();

    await expect(page).toHaveURL(/\/notes\?material_id=/);
    await expect(page.getByRole("menu")).toBeHidden();
  });

  test("opens as a bottom sheet on a touch screen", async ({ page, isMobile }) => {
    test.skip(!isMobile, "phone projects only");
    await mockApi(page);
    await page.goto("/notes");

    await page.getByRole("button", { name: "Actions" }).first().click();

    const box = await page.getByRole("menu").boundingBox();
    const viewport = page.viewportSize();
    expect(box && viewport && Math.round(box.y + box.height)).toBe(viewport?.height);
    expect(box?.x).toBe(0);
  });

  test("closes on Escape", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await page.getByRole("button", { name: "Actions" }).first().click();

    await page.keyboard.press("Escape");

    await expect(page.getByRole("menu")).toBeHidden();
  });

  test("links the next note to the created one from its alert", async ({ page }) => {
    await mockApi(page);
    const alert = await addNote(page);
    await page.getByLabel("Content").fill("The next thought");
    const actions = alert.getByRole("button", { name: "Actions" });
    await settleOn(page, actions);

    const outer = await alert.boundingBox();
    const inner = await actions.boundingBox();
    expect(outer).not.toBeNull();
    expect(inner).not.toBeNull();
    if (outer && inner) {
      expect(inner.x).toBeGreaterThanOrEqual(outer.x);
      expect(inner.y).toBeGreaterThanOrEqual(outer.y);
      expect(inner.x + inner.width).toBeLessThanOrEqual(outer.x + outer.width);
      expect(inner.y + inner.height).toBeLessThanOrEqual(outer.y + outer.height);
    }
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);

    await actions.click();
    await page.getByRole("menuitem", { name: "Add link" }).click();

    await expect(page.getByLabel("Linked note id")).toHaveValue(NOTE_ID);
    await expect(page.getByLabel("Content")).toHaveValue("The next thought");
    await expect(page.getByRole("menu")).toBeHidden();
  });

  test("opens the created note in a new tab from the keyboard and keeps the form", async ({
    page,
    context,
  }) => {
    await mockApi(context);
    const alert = await addNote(page);
    await page.getByLabel("Content").fill("The next thought");

    const actions = alert.getByRole("button", { name: "Actions" });
    await settleOn(page, actions);

    await actions.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("menuitem", { name: "Open" })).toBeFocused();
    const [tab] = await Promise.all([context.waitForEvent("page"), page.keyboard.press("Enter")]);

    await expect(tab).toHaveURL(new RegExp(`/notes/${NOTE_ID}$`));
    await expect(page.getByLabel("Content")).toHaveValue("The next thought");
  });

  async function openNote(page: Page): Promise<Locator> {
    await mockApi(page);
    await page.goto(`/notes/${NOTE_ID}`);
    await page.waitForLoadState("networkidle");
    await page.evaluate(() => document.fonts.ready);
    const note = page.locator("div.note");
    await settleOn(page, note.getByRole("button", { name: "Actions" }));
    return note;
  }

  async function expectInsideViewport(page: Page, menu: Locator): Promise<void> {
    await expect(menu).toBeVisible();
    const box = await menu.boundingBox();
    const viewport = page.viewportSize();
    if (!box || !viewport) {
      throw new Error("The menu has no box");
    }
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(viewport.width);
    expect(box.y + box.height).toBeLessThanOrEqual(viewport.height);
  }

  test("opens on the note page from the keyboard and fits the screen", async ({ page }) => {
    const note = await openNote(page);

    await note.getByRole("button", { name: "Actions" }).focus();
    await page.keyboard.press("Enter");

    await expectInsideViewport(page, page.getByRole("menu"));
    await expect(page.getByRole("menuitem", { name: "Edit" })).toBeFocused();
    await expect(page.getByRole("menuitem", { name: /^Open cards \(\d+\)$/ })).toBeVisible();
    await page.keyboard.press("ArrowUp");
    await expect(page.getByRole("menuitem", { name: "Open material notes" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/notes\?material_id=/);
  });

  test("opens on the note page with a right click", async ({ page, isMobile }) => {
    test.skip(isMobile, "a phone has no right button");
    const note = await openNote(page);

    await note.getByText(/^Note number/).click({ button: "right" });

    await expectInsideViewport(page, page.getByRole("menu"));
  });

  test("opens on the note page with a long press", async ({ page, isMobile }) => {
    test.skip(!isMobile, "phone projects only");
    const note = await openNote(page);
    const target = note.getByText(/^Note number/);
    const box = await target.boundingBox();
    if (!box) {
      throw new Error("The note has no box");
    }

    await target.dispatchEvent("pointerdown", {
      pointerType: "touch",
      clientX: box.x + box.width / 2,
      clientY: box.y + box.height / 2,
    });

    await expectInsideViewport(page, page.getByRole("menu"));
  });
});
