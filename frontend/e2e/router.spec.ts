import { expect, type Page, test } from "@playwright/test";

import { mockApi, mockUuid } from "./support/mockApi";

const MATERIAL_ID = mockUuid("material", 0);
const NOTE_ID = mockUuid("note", 0);
// Routing does not depend on the viewport: the two target screens, the desktop one in two engines.
const VIEWPORT_WIDTHS = [440, 1920];
const LOADING = /^Loading/;

test.skip(
  ({ viewport }) => !VIEWPORT_WIDTHS.includes(viewport?.width ?? 0),
  "one phone and one monitor are enough",
);

/** The pathnames and queries of the API requests the page sends, in their order. */
function recordRequests(page: Page): URL[] {
  const urls: URL[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/api/")) {
      urls.push(url);
    }
  });
  return urls;
}

function countOf(requests: readonly URL[], pathname: string): number {
  return requests.filter((url) => url.pathname === pathname).length;
}

function chunkOf(pageName: string): RegExp {
  return new RegExp(`/assets/${pageName}-[^/]+\\.js$`);
}

/** Keeps the code of a page from arriving until the returned function is called. */
async function holdChunk(page: Page, pageName: string): Promise<() => void> {
  let release = () => {};
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(chunkOf(pageName), async (route) => {
    await released;
    await route.continue();
  });
  return () => release();
}

async function openSection(page: Page, isMobile: boolean, name: string): Promise<void> {
  if (isMobile) {
    await page.getByRole("button", { name: "Open menu" }).click();
  }
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("link", { name, exact: true })
    .click();
}

function subnavLink(page: Page, name: string) {
  return page.locator(".subnavbar").getByRole("link", { name, exact: true });
}

/** An anonymous visitor who becomes a user with the first login. */
async function mockAnonymous(page: Page): Promise<void> {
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
}

async function logIn(page: Page): Promise<void> {
  await page.getByLabel("Username").fill("reader");
  await page.getByLabel("Password").fill("password");
  await page.getByRole("button", { name: "Log in" }).click();
}

test.describe("login", () => {
  test("an anonymous visitor asks only for the session and returns with the query", async ({
    page,
  }) => {
    await mockApi(page);
    await mockAnonymous(page);
    const requests = recordRequests(page);

    await page.goto(`/notes?material_id=${MATERIAL_ID}&query=replication`);

    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByLabel("Username")).toBeVisible();
    expect([...new Set(requests.map((url) => url.pathname))]).toEqual(["/api/v1/auth/me"]);

    await logIn(page);

    await expect(page).toHaveURL(`/notes?material_id=${MATERIAL_ID}&query=replication`);
    await expect(page.locator(".note").first()).toBeVisible();
    expect(countOf(requests, "/api/v1/notes/search")).toBe(1);
  });

  test("a session lost in the middle of work leads back to the same page", async ({
    page,
    isMobile,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await expect(page.locator(".material.reading").first()).toBeVisible();
    let isLoggedIn = false;
    await page.route("**/api/v1/cards/**", (route) =>
      isLoggedIn
        ? route.fallback()
        : route.fulfill({ status: 401, json: { detail: "Not authenticated" } }),
    );
    await page.route("**/api/v1/auth/login", (route) => {
      isLoggedIn = true;
      return route.fulfill({ json: { username: "reader" } });
    });

    await openSection(page, isMobile, "Cards");
    await expect(page).toHaveURL(/\/login$/);
    await logIn(page);

    await expect(page).toHaveURL(/\/cards$/);
    await expect(page.locator(".card").first()).toBeVisible();
    // The login page took the place of the cards in the history.
    await page.goBack();
    await expect(page).toHaveURL(/\/materials\/reading$/);
  });

  test("a session lost before the code of a page arrives leads back to that page", async ({
    page,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await expect(page.locator(".material.reading").first()).toBeVisible();
    const release = await holdChunk(page, "ListMaterialsQueuePage");
    let isLoggedIn = false;
    await page.route("**/api/v1/materials/queue?*", (route) =>
      isLoggedIn
        ? route.fallback()
        : route.fulfill({ status: 401, json: { detail: "Not authenticated" } }),
    );
    await page.route("**/api/v1/auth/login", (route) => {
      isLoggedIn = true;
      return route.fulfill({ json: { username: "reader" } });
    });

    await subnavLink(page, "Queue").click();
    await expect(page).toHaveURL(/\/login$/);
    release();
    await logIn(page);

    await expect(page).toHaveURL(/\/materials\/queue$/);
  });
});

test.describe("addresses", () => {
  for (const path of ["/no-such-page", "/materials/no-such-page", "/cards/add/more"]) {
    test(`${path} is a page that is not found, without a request`, async ({ page }) => {
      await mockApi(page);
      const requests = recordRequests(page);

      await page.goto(path);

      await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
      await expect(page).toHaveURL(path);
      expect(requests).toEqual([]);

      await page.getByRole("link", { name: "Go to materials" }).click();
      await expect(page).toHaveURL(/\/materials\/reading$/);
    });
  }

  test("the root and a section lead to their first page without a step in the history", async ({
    page,
    isMobile,
  }) => {
    await mockApi(page);
    await page.goto("/");
    await expect(page).toHaveURL(/\/materials\/reading$/);
    await expect(page.locator(".material.reading").first()).toBeVisible();

    await openSection(page, isMobile, "Cards");
    await expect(page).toHaveURL(/\/cards$/);
    await page.goBack();
    await expect(page).toHaveURL(/\/materials\/reading$/);
    await page.goForward();
    await expect(page).toHaveURL(/\/cards$/);
  });
});

test.describe("waiting for a page", () => {
  test("a new section shows its address, navigation and loading line at once", async ({
    page,
    isMobile,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await expect(page.locator(".material.reading").first()).toBeVisible();
    const release = await holdChunk(page, "SearchNotesPage");

    await openSection(page, isMobile, "Notes");

    await expect(page).toHaveURL(/\/notes$/);
    await expect(page.locator("main")).toHaveText(LOADING);
    await expect(subnavLink(page, "Graph")).toBeVisible();

    release();
    await expect(page.locator(".note").first()).toBeVisible();
  });

  test("a page of the same section stays on screen until the next one is there", async ({
    page,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await expect(page.locator(".material.reading").first()).toBeVisible();
    const release = await holdChunk(page, "ListMaterialsQueuePage");

    await subnavLink(page, "Queue").click();

    await expect(page).toHaveURL(/\/materials\/queue$/);
    await expect(page.locator(".material.reading").first()).toBeVisible();

    release();
    await expect(page.locator(".queue-item").first()).toBeVisible();
  });

  test("a slow answer keeps the header and shows the loading line of the page", async ({
    page,
  }) => {
    await mockApi(page);
    let release = () => {};
    const released = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route("**/api/v1/materials/queue*", async (route) => {
      await released;
      await route.fallback();
    });

    await page.goto("/materials/queue");

    await expect(subnavLink(page, "Queue")).toBeVisible();
    await expect(page.locator("main")).toHaveText(LOADING);

    release();
    await expect(page.locator(".queue-item").first()).toBeVisible();
  });

  test("a refused request is an error inside the page", async ({ page }) => {
    await mockApi(page);
    await page.route("**/api/v1/materials/queue*", (route) =>
      route.fulfill({ status: 400, json: { detail: "Invalid nextToken" } }),
    );

    await page.goto("/materials/queue");

    await expect(page.locator("main").getByRole("alert")).toHaveText("Invalid nextToken");
    await expect(page.getByRole("button", { name: "Search" })).toBeVisible();
    await expect(subnavLink(page, "Reading")).toBeVisible();
  });
});

test.describe("a page whose code did not load", () => {
  test("says so, gives way to other pages and loads after a retry", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await expect(page.locator(".material.reading").first()).toBeVisible();
    // The answer of nginx for a file that the new release does not have.
    await page.route(chunkOf("ListMaterialsQueuePage"), (route) =>
      route.fulfill({ status: 404, body: "" }),
    );
    const failure = page.locator("main").getByRole("alert");

    await subnavLink(page, "Queue").click();

    await expect(failure).toContainText("This page failed to show");
    await expect(page).toHaveURL(/\/materials\/queue$/);

    await subnavLink(page, "Completed").click();
    await expect(page.locator(".material").first()).toBeVisible();
    await expect(failure).toBeHidden();

    await subnavLink(page, "Queue").click();
    await expect(failure).toContainText("This page failed to show");
    await page.unroute(chunkOf("ListMaterialsQueuePage"));
    await page.getByRole("button", { name: "Try again" }).click();

    await expect(page.locator(".queue-item").first()).toBeVisible();
    await expect(page).toHaveURL(/\/materials\/queue$/);
  });
});

test.describe("moving between pages", () => {
  test("keeps the focus on the link and the scroll, and restarts the entrance", async ({
    page,
  }) => {
    await mockApi(page);
    await page.goto("/materials/reading");
    await subnavLink(page, "Queue").click();
    await expect(page.locator(".queue-item").first()).toBeVisible();
    await subnavLink(page, "Reading").click();
    await expect(page.locator(".material.reading").first()).toBeVisible();
    // Both pages are in the cache now: neither gets shorter while it loads.
    const main = page.locator("main");
    const phase = await main.getAttribute("data-page-enter");
    await page.evaluate(() => window.scrollTo({ top: 60, behavior: "instant" }));

    // A click of Playwright would scroll by itself.
    await subnavLink(page, "Queue").evaluate((link: HTMLElement) => {
      link.focus({ preventScroll: true });
      link.click();
    });
    await expect(page.locator(".queue-item").first()).toBeVisible();

    await expect(subnavLink(page, "Queue")).toBeFocused();
    expect(await page.evaluate(() => window.scrollY)).toBe(60);
    await expect(main).toHaveAttribute("data-page-enter", phase === "a" ? "b" : "a");
  });

  test("a new address of the same page neither restarts the entrance nor repeats a request", async ({
    page,
  }) => {
    await mockApi(page);
    const requests = recordRequests(page);
    await page.goto("/reading_logs");
    await expect(page.locator(".record").first()).toBeVisible();
    const main = page.locator("main");
    const phase = await main.getAttribute("data-page-enter");

    await page.getByLabel("From date").fill("2026-11-01");

    await expect(page).toHaveURL("/reading_logs?from_date=2026-11-01");
    await expect
      .poll(() => countOf(requests, "/api/v1/reading_logs/"), "one request per address")
      .toBe(2);
    await page.goBack();
    await expect(page.getByLabel("From date")).toHaveValue("");
    await expect(main).toHaveAttribute("data-page-enter", phase ?? "");
    expect(countOf(requests, "/api/v1/reading_logs/")).toBe(2);
  });
});

/** Every page with a loader: the address, its main request and the query the address turns into. */
const WARMED_PAGES = [
  {
    path: "/materials/queue?title_query=sicp&material_type=book",
    chunk: "ListMaterialsQueuePage",
    request: "/api/v1/materials/queue",
    query: { title_query: "sicp", material_type: "book", order: "desc", page_size: "20" },
  },
  {
    path: "/materials/reading",
    chunk: "ListReadingMaterialsPage",
    request: "/api/v1/materials/reading",
    query: { order: "desc", page_size: "20" },
  },
  {
    path: "/materials/completed?is_outlined=false&tags_query=python",
    chunk: "ListCompletedMaterialsPage",
    request: "/api/v1/materials/completed",
    query: { is_outlined: "false", tags_query: "python", order: "desc", page_size: "20" },
  },
  {
    path: `/materials/completed/${MATERIAL_ID}`,
    chunk: "CompletedMaterialPage",
    request: `/api/v1/materials/${MATERIAL_ID}`,
    query: {},
  },
  {
    path: "/materials/repeat?only_outlined=on",
    chunk: "ListRepeatMaterialsPage",
    request: "/api/v1/materials/repeat",
    query: { only_outlined: "true", order: "asc", page_size: "20" },
  },
  {
    path: "/materials/rereading",
    chunk: "ListRereadingMaterialsPage",
    request: "/api/v1/materials/rereading",
    query: { order: "desc", page_size: "20" },
  },
  {
    path: `/materials/update?material_id=${MATERIAL_ID}`,
    chunk: "UpdateMaterialPage",
    request: `/api/v1/materials/${MATERIAL_ID}`,
    query: {},
  },
  {
    path: `/notes?material_id=${MATERIAL_ID}&chapter=&tags_query=python`,
    chunk: "SearchNotesPage",
    request: "/api/v1/notes/search",
    query: {
      material_id: MATERIAL_ID,
      chapter: "",
      tags_query: "python",
      order: "asc",
      page_size: "10",
    },
  },
  {
    path: "/notes?query=replication&mode=hybrid",
    chunk: "SearchNotesPage",
    request: "/api/v1/notes/search",
    query: { query: "replication", mode: "hybrid", page_size: "20" },
  },
  {
    path: `/notes/${NOTE_ID}`,
    chunk: "NotePage",
    request: `/api/v1/notes/${NOTE_ID}`,
    query: {},
  },
  {
    path: `/notes/note?note_id=${NOTE_ID}`,
    chunk: "NotePage",
    request: `/api/v1/notes/${NOTE_ID}`,
    query: {},
  },
  {
    path: `/notes/${NOTE_ID}/update`,
    chunk: "UpdateNotePage",
    request: `/api/v1/notes/${NOTE_ID}`,
    query: {},
  },
  {
    path: `/reading_logs?material_id=${MATERIAL_ID}&from_date=2026-11-01`,
    chunk: "ListReadingLogsPage",
    request: "/api/v1/reading_logs/",
    query: {
      material_id: MATERIAL_ID,
      from_date: "2026-11-01",
      order: "desc",
      page_size: "20",
    },
  },
  {
    path: `/cards?material_id=${MATERIAL_ID}`,
    chunk: "ListCardsPage",
    request: "/api/v1/cards/",
    query: { material_id: MATERIAL_ID, order: "desc", page_size: "20" },
  },
];

test.describe("the first request of a page", () => {
  for (const { path, request, query } of WARMED_PAGES) {
    test(`${path} asks once, for what the address says`, async ({ page }) => {
      await mockApi(page);
      const requests = recordRequests(page);

      await page.goto(path);
      await expect(page.locator(".motivation__goal")).toBeVisible();
      await expect(page.locator("main")).not.toHaveText(LOADING);
      await page.waitForLoadState("networkidle");

      const sent = requests.filter((url) => url.pathname === request);
      expect(sent.map((url) => Object.fromEntries(url.searchParams))).toEqual([query]);
    });
  }

  for (const { path, chunk, request } of WARMED_PAGES) {
    test(`${path} does not wait for the code of the page`, async ({ page }) => {
      await mockApi(page);
      const requests = recordRequests(page);
      const release = await holdChunk(page, chunk);

      await page.goto(path);

      await expect.poll(() => countOf(requests, request)).toBe(1);
      await expect(page.locator("main")).toHaveText(LOADING);
      release();
      await expect(page.locator("main")).not.toHaveText(LOADING);
    });
  }
});
