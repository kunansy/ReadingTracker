import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page, type Request } from "@playwright/test";

import { mockApi, mockUuid } from "./support/mockApi";

const QUEUE_PATH = "/api/v1/materials/queue";
const COMPLETED_PATH = "/api/v1/materials/completed";

const FOUND = {
  estimates: [
    {
      material: {
        material_id: mockUuid("material", 0),
        title: "SICP",
        authors: "Harold Abelson, Gerald Jay Sussman",
        pages: 657,
        material_type: "book",
        tags: ["lisp"],
        link: null,
        added_at: "2026-01-02T03:04:05Z",
        is_outlined: false,
      },
      will_be_started: null,
      will_be_completed: null,
      expected_duration: null,
    },
  ],
  mean: { book: 40 },
  next_token: null,
  total_count: 1,
};

/** Waits for the list request that carries `param`, made by `action`. */
async function searched(
  page: Page,
  pathname: string,
  param: string,
  action: () => Promise<void>,
): Promise<URLSearchParams> {
  const isSearch = (candidate: Request) => {
    const url = new URL(candidate.url());
    return url.pathname === pathname && url.searchParams.has(param);
  };
  const [request] = await Promise.all([page.waitForRequest(isSearch), action()]);
  return new URL(request.url()).searchParams;
}

test.describe("materials search", () => {
  test("the queue is searched by title and shows no estimates of the found", async ({ page }) => {
    await mockApi(page);
    await page.route(`**${QUEUE_PATH}?*`, (route) =>
      new URL(route.request().url()).searchParams.has("title_query")
        ? route.fulfill({ json: FOUND })
        : route.fallback(),
    );
    await page.goto("/materials/queue");
    await expect(page.getByText(/Will be started/).first()).toBeVisible();

    const query = await searched(page, QUEUE_PATH, "title_query", () =>
      page.getByLabel("Title").fill("sicp"),
    );

    expect(query.get("title_query")).toBe("sicp");
    await expect(page.getByText("Title: «SICP»")).toBeVisible();
    await expect(page.getByText(/Will be started/)).toHaveCount(0);

    await page.getByRole("button", { name: "Search" }).click();
    await expect(page).toHaveURL(/\/materials\/queue\?title_query=sicp$/);
  });

  for (const colorScheme of ["light", "dark"] as const) {
    test(`a typo shows the similar titles, ${colorScheme}`, async ({ page }) => {
      // An item that is still fading in has less contrast than its colours give.
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await mockApi(page);
      const [found] = FOUND.estimates;
      const estimates = [
        { ...found, material: { ...found!.material, title: "Схема-терапия Джеффри Янга" } },
      ];
      await page.route(`**${QUEUE_PATH}?*`, (route) =>
        route.fulfill({ json: { ...FOUND, estimates, title_match: "similar" } }),
      );

      await page.goto("/materials/queue?title_query=тирапия&author=sussman");

      await expect(page.getByText("No exact matches, showing similar titles")).toBeVisible();
      await expect(page.locator("mark")).toHaveText(["терапия", "Sussman"]);
      const results = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
      expect(results.violations.flatMap((violation) => violation.nodes)).toEqual([]);
    });
  }

  test("the queue restores the search from the URL", async ({ page }) => {
    await mockApi(page);

    const query = await searched(page, QUEUE_PATH, "author", () =>
      page.goto("/materials/queue?author=Sussman&tags_query=lisp").then(() => undefined),
    );

    expect(query.get("author")).toBe("Sussman");
    expect(query.get("tags_query")).toBe("lisp");
    await expect(page.getByLabel("Author")).toHaveValue("Sussman");
    await expect(page.getByRole("button", { name: "Remove lisp" })).toBeVisible();
  });

  test("the completed materials are searched by title and author", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/completed");

    await page.getByLabel("Title").fill("архитектура");
    const query = await searched(page, COMPLETED_PATH, "author", () =>
      page.getByLabel("Author").fill("Мартин"),
    );

    expect(query.get("author")).toBe("Мартин");
    expect(query.get("title_query")).toBe("архитектура");

    await page.getByRole("button", { name: "Search" }).click();
    await expect(page).toHaveURL(/title_query=.+&author=/);
  });

  test("an author is suggested in any case and completes the search", async ({ page }) => {
    await mockApi(page);
    await page.route("**/api/v1/materials/authors", (route) =>
      route.fulfill({ json: { authors: ["Илья Мутовин", "Эрик Кандель"] } }),
    );
    await page.goto("/materials/completed");

    const author = page.getByRole("combobox", { name: "Author" });
    await author.click();
    await author.fill("мутовин");
    await expect(page.getByRole("option")).toHaveText(["Илья Мутовин"]);

    const chosen = page.waitForRequest(
      (request) => new URL(request.url()).searchParams.get("author") === "Илья Мутовин",
    );
    await page.getByRole("option", { name: "Илья Мутовин" }).click();
    await chosen;

    await expect(author).toHaveValue("Илья Мутовин");
    await expect(page.getByRole("listbox")).toHaveCount(0);
  });

  test("Enter searches by the typed part of an author", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/completed");

    const author = page.getByRole("combobox", { name: "Author" });
    await author.fill("мутовин");
    await author.press("Enter");

    await expect(page).toHaveURL(/author=/);
    expect(new URL(page.url()).searchParams.get("author")).toBe("мутовин");
  });

  test("the material type can be cleared like the other searches", async ({ page }) => {
    await mockApi(page);
    await page.goto("/materials/completed?material_type=book");
    const materialType = page.getByRole("combobox", { name: "Material type" });
    await expect(materialType).toHaveValue("book");
    // The type gives the field its native clear button.
    await expect(materialType).toHaveAttribute("type", "search");

    const unfiltered = page.waitForRequest((request) => {
      const url = new URL(request.url());
      return url.pathname === COMPLETED_PATH && !url.searchParams.has("material_type");
    });
    await materialType.fill("");
    await unfiltered;

    await expect(materialType).toHaveValue("");
  });

  test.describe("with a mouse", () => {
    test.skip(({ hasTouch }) => hasTouch, "needs a mouse");

    test.beforeEach(async ({ page }) => {
      await mockApi(page);
      await page.route("**/api/v1/materials/authors", (route) =>
        route.fulfill({ json: { authors: ["Александр Мутовкин", "Илья Мутовин"] } }),
      );
      await page.goto("/materials/completed");
    });

    test("an author under the moving pointer is highlighted", async ({ page }) => {
      await page.getByRole("combobox", { name: "Author" }).fill("мут");
      const option = page.getByRole("option", { name: "Илья Мутовин" });

      await option.hover();

      await expect(option).toHaveAttribute("data-highlighted", "true");
      await expect(page.locator('[data-highlighted="true"]')).toHaveCount(1);
    });

    test("a list opened under a resting pointer leaves Enter to the search", async ({ page }) => {
      const author = page.getByRole("combobox", { name: "Author" });
      await author.fill("мут");
      const box = await page.getByRole("option", { name: "Илья Мутовин" }).boundingBox();
      expect(box).not.toBeNull();
      await author.press("Escape");
      await page.mouse.move(box!.x + box!.width / 2, box!.y + box!.height / 2);

      await author.pressSequentially("о");
      const option = page.getByRole("option", { name: "Илья Мутовин" });
      await expect(option).toBeVisible();
      // The browser reports the element under the resting pointer only after a repaint.
      await expect.poll(() => option.evaluate((element) => element.matches(":hover"))).toBe(true);
      await author.press("Enter");

      await expect(page).toHaveURL(/author=/);
      expect(new URL(page.url()).searchParams.get("author")).toBe("муто");
    });
  });
});
