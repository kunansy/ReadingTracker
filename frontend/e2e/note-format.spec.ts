import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { mockApi, mockUuid, NOTE_SOURCE } from "./support/mockApi";

const NOTE_ID = mockUuid("note", 0);
const THEMES = ["light", "dark"] as const;
const PAGES = [
  { name: "note", path: `/notes/${NOTE_ID}` },
  { name: "search", path: "/notes" },
  { name: "cards", path: "/cards" },
  { name: "card form", path: "/cards/add" },
];

for (const theme of THEMES) {
  for (const { name, path } of PAGES) {
    test(`the ${name} page shows a formatted note, ${theme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await mockApi(page, [NOTE_SOURCE]);
      await page.goto(path);
      await expect(page.locator(".note-content blockquote").first()).toBeAttached();
      for (const summary of await page.locator("details.answer > summary").all()) {
        await summary.click();
      }

      const content = page.locator(".note-content:has(blockquote)").first();
      await expect(content.locator("strong").first()).toHaveText("«Replication»");
      await expect(content).toContainText("keeps a copy → on several machines, see vector<int>");
      await expect(content).toContainText("x^2 and a1∗b2∗c, it costs $5 and $10");
      await expect(content.locator("math")).toHaveCount(3);
      await expect(content.locator(".hljs-keyword").first()).toHaveText("def");
      await expect(content.locator("blockquote").first()).toContainText(
        "Пора, красавица, «проснись»",
      );
      await expect(content.locator("pre code")).toContainText(
        '-> str:\n    return "a" if position ^ 2',
      );

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow, "horizontal overflow, px").toBeLessThanOrEqual(0);

      const { violations } = await new AxeBuilder({ page }).include(".note-content").analyze();
      expect(violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html ?? ""}`)).toEqual([]);
    });
  }
}

test("the cards of a strip hold no tab stops and no scrollers of their own", async ({ page }) => {
  await mockApi(page, [NOTE_SOURCE]);
  await page.goto(`/notes/${NOTE_ID}`);
  const strip = page.locator(".note-strip__content");
  await expect(strip.locator("math").first()).toBeAttached();

  await expect(strip.locator("[tabindex]")).toHaveCount(0);
  const scrollers = await strip.locator("*").evaluateAll((elements) =>
    elements
      .filter((element) => element.scrollWidth > element.clientWidth)
      .map((element) => getComputedStyle(element).overflowX)
      .filter((overflow) => ["auto", "scroll"].includes(overflow)),
  );
  expect(scrollers).toEqual([]);
});

test("a formula neither stretches nor empties the card of a strip", async ({ page }) => {
  const cardSize = async (source: string) => {
    await mockApi(page, [source]);
    await page.goto(`/notes/${NOTE_ID}`);
    const content = page.locator(".note-strip__content").first();
    await expect(content.locator("math")).toHaveCount(source.split("$").length > 1 ? 1 : 0);
    const { width, height } = (await content.boundingBox()) ?? { width: 0, height: 0 };
    return { width, height };
  };
  const text = "word ".repeat(300);

  const plain = await cardSize(text);
  const withFormula = await cardSize(`${text}\n\n$$${"x + ".repeat(100)}y$$`);

  expect(withFormula.width).toBeCloseTo(plain.width, 0);
  expect(Math.abs(withFormula.height - plain.height)).toBeLessThan(plain.height / 4);
});

test("a wide formula is scrolled from its start with the keyboard", async ({ page }) => {
  await mockApi(page, [`$$${"x + ".repeat(200)}y$$`]);
  await page.goto(`/notes/${NOTE_ID}`);
  const formula = page.getByRole("group", { name: "Formula" }).first();
  await expect(formula.locator("math")).toBeAttached();

  const start = await formula.evaluate((element) => {
    const first = element.querySelector("mi")?.getBoundingClientRect().left ?? 0;
    return first - element.getBoundingClientRect().left;
  });
  expect(start).toBeGreaterThanOrEqual(0);

  await formula.focus();
  await expect
    .poll(async () => {
      // WebKit ends the scroll with the press: one of 0 ms can end before its first frame.
      await page.keyboard.press("ArrowRight", { delay: 50 });
      return formula.evaluate((element) => element.scrollLeft);
    })
    .toBeGreaterThan(0);
});

for (const path of [`/notes/${NOTE_ID}`, "/notes", "/cards"]) {
  test(`only a wide formula of a line is a scroller and a tab stop, ${path}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    const wide = `$${"x + ".repeat(150)}y$.`;
    await mockApi(page, [String.raw`short $\hat{x} + \log n$, wide ${wide}`]);
    await page.goto(path);
    const content = page.locator(".note-content").first();
    await expect(content.locator("math")).toHaveCount(2);

    await expect(content.getByRole("group", { name: "Formula" })).toHaveCount(1);
    await expect(content.locator(".formula").first()).not.toHaveAttribute("tabindex");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, "horizontal overflow, px").toBeLessThanOrEqual(0);

    const { violations } = await new AxeBuilder({ page }).include(".note-content").analyze();
    expect(violations.map(({ id }) => id)).toEqual([]);
  });
}

test("a formula does not cover what is outside its note", async ({ page }) => {
  await mockApi(page, [String.raw`$\rule[10em]{20em}{20em}$`]);
  await page.goto(`/notes/${NOTE_ID}`);
  const content = page.locator(".note-content").first();
  await expect(content.locator("math")).toBeAttached();

  const isCovering = await content.evaluate((note) => {
    const { left, top } = note.getBoundingClientRect();
    return note.contains(document.elementFromPoint(left + 20, top - 20));
  });
  expect(isCovering).toBe(false);
});

for (const name of ["aligned", "align"]) {
  test(`the columns of ${name} meet at the sign`, async ({ page }) => {
    await mockApi(page, [
      String.raw`$$\begin{${name}} long + name &= 1 \\ x &= 1 + 2 + 3 \end{${name}}$$`,
    ]);
    await page.goto(`/notes/${NOTE_ID}`);
    const signs = page.locator(".note-content").first().locator("mo", { hasText: "=" });
    await expect(signs).toHaveCount(2);

    const [first, second] = await signs.evaluateAll((elements) =>
      elements.map((element) => element.getBoundingClientRect().left),
    );
    expect(Math.abs((first ?? 0) - (second ?? 0))).toBeLessThan(1);

    const gap = await page
      .locator(".note-content")
      .first()
      .evaluate((note) => {
        const x = Array.from(note.querySelectorAll("mi")).at(-1)?.getBoundingClientRect();
        const sign = Array.from(note.querySelectorAll("mo"))
          .filter((mo) => mo.textContent === "=")
          .at(-1)
          ?.getBoundingClientRect();
        return (sign?.left ?? 0) - (x?.right ?? 0);
      });
    expect(gap).toBeLessThan(20);
  });
}

for (const theme of THEMES) {
  test(`the found words are marked in the text only, ${theme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await mockApi(page, [
      "Replication of **atoms**: `replication<int>`, $atoms^2$, [the replication](https://example.com/replication/intro)",
    ]);
    await page.goto("/notes?query=replication+atoms");

    const content = page.locator("div.note-content").first();
    await expect(content.locator("math msup")).toBeVisible();
    await expect(content.locator("mark")).toHaveText(["Replication", "atoms", "replication"]);
    await expect(content.locator("mark").first()).toHaveCSS("padding-left", "0px");
    await expect(content.locator("code")).toHaveText("replication<int>");
    await expect(content.locator("code mark, .formula mark")).toHaveCount(0);
    await expect(content.getByRole("link", { name: "the replication" })).toHaveAttribute(
      "href",
      "https://example.com/replication/intro",
    );

    const { violations } = await new AxeBuilder({ page }).include(".note-content").analyze();
    expect(violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html ?? ""}`)).toEqual([]);
  });
}

const LIBRARY_CHUNK = /\/assets\/(renderFormula|highlightCode)-/;

test("a page without formulas and known code loads no library", async ({ page }) => {
  const requested: string[] = [];
  page.on("request", (request) => requested.push(request.url()));
  await mockApi(page, ["It costs $5 and $10, `$x$`\n\n```go\nfunc main() {}\n```"]);
  await page.goto(`/notes/${NOTE_ID}`);
  // A note asks for its libraries when it is shown, and the strips come after the note itself.
  for (const strip of ["Similar notes", "Notes sharing tags"]) {
    await expect(page.getByRole("region", { name: strip }).locator("pre").first()).toBeVisible();
  }
  await expect(page.locator("div.note .note-content pre")).toBeVisible();

  expect(requested.filter((url) => url.includes("/assets/")).length).toBeGreaterThan(0);
  expect(requested.filter((url) => LIBRARY_CHUNK.test(url))).toEqual([]);
});

test("the source stays readable when the libraries do not load", async ({ page }) => {
  await mockApi(page, [NOTE_SOURCE]);
  await page.route(LIBRARY_CHUNK, (route) => route.abort());
  const failed = Promise.all(
    ["renderFormula", "highlightCode"].map((name) =>
      page.waitForEvent("requestfailed", (request) => request.url().includes(name)),
    ),
  );
  await page.goto(`/notes/${NOTE_ID}`);
  await failed;

  const content = page.locator(".note-content").first();
  await expect(content).toContainText("$a_1 * b_2 * c$");
  await expect(content).toContainText(String.raw`\int_0^\infty e^{-x} dx`);
  await expect(content.locator("pre code")).toContainText("def log(position: int = 42)");
});

test("Alt with an arrow makes an index of the selection", async ({ page }) => {
  await mockApi(page);
  await page.goto("/notes/add");
  const field = page.getByLabel("Content");
  await field.fill("about 1025 atoms");
  await field.evaluate((element: HTMLTextAreaElement) => element.setSelectionRange(8, 10));
  await field.press("Alt+ArrowUp");

  await expect(field).toHaveValue("about $10^{25}$ atoms");
  await expect
    .poll(() => field.evaluate((element: HTMLTextAreaElement) => element.selectionStart))
    .toBe("about $10^{".length);
  await page.keyboard.type("7");
  await expect(field).toHaveValue("about $10^{7}$ atoms");
});

test("the items of a list in a card start on one line", async ({ page }) => {
  await mockApi(page, ["- one\n- a much longer second item"]);
  await page.goto("/cards");

  const items = page.locator(".note-content ul").first().locator("li");
  await expect(items).toHaveText(["one", "a much longer second item"]);
  const [first, second] = await items.evaluateAll((elements) =>
    elements.map((element) => {
      const text = document.createRange();
      text.selectNodeContents(element);
      return text.getBoundingClientRect().left;
    }),
  );

  expect(second).toBe(first);
});

test("the edit form shows and sends the source of the note", async ({ page }) => {
  await mockApi(page, [NOTE_SOURCE]);
  await page.goto(`/notes/${NOTE_ID}/update`);
  await expect(page.getByLabel("Content")).toHaveValue(NOTE_SOURCE);

  const saved = page.waitForRequest((request) => request.method() === "PATCH");
  await page.getByRole("button", { name: "Save" }).click();

  expect((await saved).postDataJSON()).toMatchObject({ content: NOTE_SOURCE });
});
