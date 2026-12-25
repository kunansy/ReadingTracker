import { expect, test, type Page, type Request } from "@playwright/test";

import type { ListRereadingMaterialsResponse } from "../src/api/schema";
import { mockApi, mockUuid } from "./support/mockApi";

const MATERIAL_ID = mockUuid("material", 0);
const NOTE_ID = mockUuid("note", 0);
// The flows do not depend on the viewport: one desktop size in two engines is enough.
const FLOW_VIEWPORT_WIDTH = 1920;

test.skip(
  ({ isMobile, viewport }) => isMobile || viewport?.width !== FLOW_VIEWPORT_WIDTH,
  "user flows run on the default desktop viewport only",
);

/** Waits for the request that `action` makes the page send. */
async function sent(
  page: Page,
  method: string,
  pathname: string,
  action: () => Promise<void>,
): Promise<Request> {
  const [request] = await Promise.all([
    page.waitForRequest(
      (candidate) =>
        candidate.method() === method && new URL(candidate.url()).pathname === pathname,
    ),
    action(),
  ]);
  return request;
}

test.describe("session", () => {
  test("logs in, returns to the page that was asked for, and logs out", async ({ page }) => {
    await mockApi(page);
    let isLoggedIn = false;
    await page.route("**/api/v1/auth/me", (route) =>
      isLoggedIn
        ? route.fulfill({ json: { username: "reader" } })
        : route.fulfill({ status: 401, json: { detail: "Not authenticated" } }),
    );
    await page.route("**/api/v1/auth/login", (route) => {
      isLoggedIn = true;
      return route.fulfill({ json: { username: "reader" } });
    });
    await page.route("**/api/v1/auth/logout", (route) => {
      isLoggedIn = false;
      return route.fulfill({ status: 204, body: "" });
    });

    await page.goto("/cards");
    await expect(page).toHaveURL(/\/login$/);

    await page.getByLabel("Username").fill("reader");
    await page.getByLabel("Password").fill("correct horse battery staple");
    const login = await sent(page, "POST", "/api/v1/auth/login", () =>
      page.getByRole("button", { name: "Log in" }).click(),
    );

    expect(login.postDataJSON()).toEqual({
      username: "reader",
      password: "correct horse battery staple",
    });
    await expect(page).toHaveURL(/\/cards$/);

    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByLabel("Password")).toHaveValue("");
  });

  test("shows the refusal and stays on the login form", async ({ page }) => {
    await mockApi(page);
    await page.route("**/api/v1/auth/me", (route) =>
      route.fulfill({ status: 401, json: { detail: "Not authenticated" } }),
    );
    await page.route("**/api/v1/auth/login", (route) =>
      route.fulfill({ status: 401, json: { detail: "Invalid username or password" } }),
    );

    await page.goto("/login");
    await page.getByLabel("Username").fill("reader");
    await page.getByLabel("Password").fill("wrong");
    await page.getByRole("button", { name: "Log in" }).click();

    await expect(page.getByRole("alert")).toHaveText("Invalid username or password");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("sends an expired session to the login page", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();

    await page.route("**/api/v1/cards/**", (route) =>
      route.fulfill({ status: 401, json: { detail: "Not authenticated" } }),
    );
    await page.getByRole("link", { name: "Cards", exact: true }).click();

    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByLabel("Username")).toBeVisible();
  });
});

test.describe("notes", () => {
  test("adds a note to the chosen material", async ({ page }) => {
    await mockApi(page);
    await page.goto(`/notes/add?material_id=${MATERIAL_ID}`);

    await page.getByLabel("Content").fill("A thought worth keeping");
    await page.getByLabel("Title").fill("Thought");
    const added = await sent(page, "POST", "/api/v1/notes/add", () =>
      page.getByRole("button", { name: "Add", exact: true }).click(),
    );

    expect(added.postDataJSON()).toMatchObject({
      material_id: MATERIAL_ID,
      title: "Thought",
      content: "A thought worth keeping",
    });
    await expect(page.getByLabel("Content")).toHaveValue("");
  });

  test("does not send a note without content", async ({ page }) => {
    await mockApi(page);
    let posts = 0;
    await page.route("**/api/v1/notes/add", (route) => {
      posts += 1;
      return route.fulfill({ status: 201, json: { note_id: NOTE_ID } });
    });
    await page.goto(`/notes/add?material_id=${MATERIAL_ID}`);

    await page.getByRole("button", { name: "Add", exact: true }).click();

    await expect(page.getByLabel("Content")).toBeFocused();
    expect(posts).toBe(0);
  });

  test("saves an edited note and opens it", async ({ page }) => {
    await mockApi(page);
    await page.goto(`/notes/${NOTE_ID}/update`);

    await page.getByLabel("Content").fill("Rewritten");
    const saved = await sent(page, "PATCH", `/api/v1/notes/${NOTE_ID}`, () =>
      page.getByRole("button", { name: "Save" }).click(),
    );

    expect(saved.postDataJSON()).toMatchObject({ content: "Rewritten" });
    await expect(page).toHaveURL(new RegExp(`/notes/${NOTE_ID}$`));
  });
});

test.describe("reading", () => {
  test("records the pages read today", async ({ page }) => {
    await mockApi(page);
    await page.goto(`/reading_logs/add?material_id=${MATERIAL_ID}`);

    await page.getByLabel("Date", { exact: true }).fill("2026-11-20");
    await page.getByLabel("Completed items").fill("35");
    const added = await sent(page, "POST", "/api/v1/reading_logs/", () =>
      page.getByRole("button", { name: "Add", exact: true }).click(),
    );

    expect(added.postDataJSON()).toEqual({
      material_id: MATERIAL_ID,
      date: "2026-11-20",
      count: 35,
    });
    await expect(page).not.toHaveURL(/\/reading_logs\/add/);
  });

  test("completes a material with the chosen date and opens it", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");

    await page.getByRole("button", { name: "Complete" }).first().click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Date").fill("2026-11-21");
    await dialog.getByLabel("With outline").check();
    const completed = await sent(page, "POST", `/api/v1/materials/${MATERIAL_ID}/complete`, () =>
      dialog.getByRole("button", { name: "Complete" }).click(),
    );

    expect(completed.postDataJSON()).toEqual({ completed_at: "2026-11-21", is_outlined: true });
    await expect(page).toHaveURL(new RegExp(`/materials/completed/${MATERIAL_ID}$`));
  });

  test("closes the completion dialog without completing on Cancel", async ({ page }) => {
    await mockApi(page);
    let posts = 0;
    await page.route("**/api/v1/materials/*/complete", (route) => {
      posts += 1;
      return route.fulfill({ status: 204, body: "" });
    });
    await page.goto("/materials/reading");

    await page.getByRole("button", { name: "Complete" }).first().click();
    await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();

    await expect(page.getByRole("dialog")).toBeHidden();
    expect(posts).toBe(0);
  });
});

/** The mocked titles list every material as being reread: here none is. */
async function mockNoRereads(page: Page): Promise<void> {
  await page.route("**/api/v1/materials/rereading-titles", (route) =>
    route.fulfill({ json: { items: {} } }),
  );
}

/** Only a reread that is read to the end can be completed. */
const FINISHED_REREADS: ListRereadingMaterialsResponse = {
  items: [
    {
      reread_id: mockUuid("reread", 0),
      material_id: MATERIAL_ID,
      title: "SICP",
      authors: "Harold Abelson",
      material_type: "book",
      pages: 657,
      started_at: "2026-11-01",
      pages_read: 657,
      percent_read: 100,
    },
  ],
  total_count: 1,
  next_token: null,
};

test.describe("rereading", () => {
  // Playwright scrolls to a button that is still moving, and a scroll closes the menu.
  test.beforeEach(({ page }) => page.emulateMedia({ reducedMotion: "reduce" }));

  test("starts a reread of a completed material on the chosen date and lists it", async ({
    page,
  }) => {
    await mockApi(page);
    await mockNoRereads(page);
    await page.goto(`/materials/completed/${MATERIAL_ID}`);
    // A font that arrives later moves the text, and the scroll that follows closes the menu.
    await page.evaluate(() => document.fonts.ready);

    await page.getByRole("button", { name: "Actions" }).first().click();
    await page.getByRole("menuitem", { name: "Re-read" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Date").fill("2026-11-22");
    const started = await sent(page, "POST", `/api/v1/materials/${MATERIAL_ID}/rereads`, () =>
      dialog.getByRole("button", { name: "Re-read" }).click(),
    );

    expect(started.postDataJSON()).toEqual({ started_at: "2026-11-22" });
    await expect(page).toHaveURL(/\/materials\/rereading#header$/);
  });

  test("returns focus to the actions button when the reread dialog is cancelled", async ({
    page,
  }) => {
    await mockApi(page);
    await mockNoRereads(page);
    await page.goto(`/materials/completed/${MATERIAL_ID}`);
    await page.evaluate(() => document.fonts.ready);

    const actions = page.getByRole("button", { name: "Actions" }).first();
    await actions.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("menuitem", { name: "Re-read" })).toBeVisible();
    await page.getByRole("menuitem", { name: "Re-read" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");

    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(actions).toBeFocused();
  });

  test("opens the reread of a material that is being reread", async ({ page }) => {
    await mockApi(page);
    await page.goto(`/materials/completed/${MATERIAL_ID}`);
    await page.evaluate(() => document.fonts.ready);

    await page.getByRole("button", { name: "Actions" }).first().click();
    await expect(page.getByRole("menuitem", { name: "Re-read" })).toHaveCount(0);
    await page.getByRole("menuitem", { name: "Open the reread" }).click();

    await expect(page).toHaveURL(/\/materials\/rereading#header$/);
  });

  test("completes a reread on the chosen date and reloads the list", async ({ page }) => {
    await mockApi(page);
    await page.route(/\/api\/v1\/materials\/rereading(\?|$)/, (route) =>
      route.fulfill({ json: FINISHED_REREADS }),
    );
    await page.goto("/materials/rereading");

    await page.getByRole("button", { name: "Complete" }).first().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Reread completion date")).toBeVisible();
    await dialog.getByLabel("Date").fill("2026-11-23");
    const completing = sent(page, "POST", `/api/v1/materials/${MATERIAL_ID}/rereads/complete`, () =>
      dialog.getByRole("button", { name: "Complete" }).click(),
    );

    const reloaded = page.waitForRequest(
      (request) =>
        request.method() === "GET" &&
        new URL(request.url()).pathname === "/api/v1/materials/rereading",
    );
    const completed = await completing;

    expect(completed.postDataJSON()).toEqual({ completed_at: "2026-11-23" });
    await reloaded;
    await expect(dialog).toBeHidden();
  });
});

test.describe("cards", () => {
  test("creates a card from a note and returns to the cards", async ({ page }) => {
    await mockApi(page);
    await page.goto("/cards/add");

    await page.getByRole("button", { name: "Choose" }).first().click();
    await expect(page.getByRole("button", { name: "Chosen" })).toBeVisible();
    await page.getByLabel("Question").fill("What does replication keep?");
    await page.getByLabel("Answer").fill("A copy of the data on several machines");
    const created = await sent(page, "POST", "/api/v1/cards/", () =>
      page.getByRole("button", { name: "Add", exact: true }).click(),
    );

    expect(created.postDataJSON()).toEqual({
      material_id: MATERIAL_ID,
      note_id: NOTE_ID,
      question: "What does replication keep?",
      answer: "A copy of the data on several machines",
    });
    await expect(page).toHaveURL(/\/cards$/);
  });
});
