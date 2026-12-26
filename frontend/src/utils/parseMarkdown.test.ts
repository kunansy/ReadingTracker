// @vitest-environment jsdom
import { marked } from "marked";
import { describe, expect, it } from "vitest";

import { NOTE_CONTENT_MAX_LENGTH as CONTENT_LIMIT } from "../api/constraints";
import { highlightCode } from "./highlightCode";
import { parseMarkdown } from "./parseMarkdown";
import { renderFormula } from "./renderFormula";

function render(src: string): HTMLDivElement {
  const host = document.createElement("div");
  host.innerHTML = parseMarkdown(src);
  return host;
}

describe("parseMarkdown", () => {
  it("renders markdown", () => {
    const host = render("**bold** and `code`");

    expect(host.querySelector("strong")?.textContent).toBe("bold");
    expect(host.querySelector("code")?.textContent).toBe("code");
  });

  it("shows a line break where the source has one", () => {
    const host = render("one\ntwo\n\nthree");

    expect(host.querySelectorAll("p")).toHaveLength(2);
    expect(host.querySelectorAll("br")).toHaveLength(1);
  });

  it.each([
    ["after a paragraph", "text\n\n    code  x"],
    ["in a list item", "- item\n\n      code  x"],
  ])("takes an indented line %s for text, as the backend does", (_name, src) => {
    const host = render(src);

    expect(host.querySelector("pre, code")).toBeNull();
    expect(host.textContent).toContain("code  x");
  });

  it("links an address in angle brackets", () => {
    const link = render("see <https://example.com/a>").querySelector("a");

    expect(link?.getAttribute("href")).toBe("https://example.com/a");
    expect(link?.textContent).toBe("https://example.com/a");
  });

  it("drops javascript: links", () => {
    const host = render("[click](javascript:alert(1)) ![x](javascript:alert(1))");

    expect(host.querySelector("a[href], img[src]")).toBeNull();
  });

  it("changes nothing in the shared instance of marked", () => {
    expect(marked.parse("<b>a</b>\nb $x*y*z$", { async: false })).toBe(
      "<p><b>a</b>\nb $x<em>y</em>z$</p>\n",
    );
  });
});

describe("HTML in a note", () => {
  it.each([
    "vector<int> and <ip>:<pid>",
    '<span class="font-code">id</span>',
    "one<br>two<br/>three",
    "<!-- a comment -->",
    "<?php echo 1 ?>",
    "<![CDATA[x]]>",
    "<!DOCTYPE html>",
    "H<sub>2</sub>O, x<sup>2</sup>",
    '<sup class="x">2</sup',
    '<img src="x" onerror="window.hacked = true">',
    "<svg/onload=alert(1)>",
    '<a href="javascript:alert(1)">x</a>',
    "<form action=/x><input name=a></form>",
    "<style>body{display:none}</style>",
    '<div id="context-menu" style="position:fixed">cover</div>',
  ])("is shown as text: %s", (src) => {
    const host = render(src.replace(/"/g, String.raw`\"`));

    expect(host.textContent.trim()).toBe(src);
    expect(host.querySelector(":not(p)")).toBeNull();
  });

  it("is shown as text when it starts a block", () => {
    const host = render("before\n<div>\n**bold**\n</div>\n\n<pre>\n  a\n</pre>");

    expect(host.querySelector("div, pre")).toBeNull();
    expect(host.querySelector("strong")?.textContent).toBe("bold");
    expect(host.textContent).toContain("<div>");
    expect(host.textContent).toContain("</pre>");
  });

  it("stays text inside code", () => {
    const host = render("`<br>` and\n\n```\n<br>&lt;\n```");

    expect(host.querySelector("p code")?.textContent).toBe("<br>");
    expect(host.querySelector("pre code")?.textContent).toBe("<br>&lt;\n");
  });

  it.each([
    '<sup onclick="alert(1)">2</sup>',
    "<sup\nonclick=alert(1)>2</sup>",
    "<sup/onmouseover=alert(1)>2</sup>",
    "<sup><script>alert(1)</script></sup>",
    "<sub><img src=x onerror=alert(1)></sub>",
    '[x](https://e.com "\\" onclick=alert(1)")',
    '![x" onerror="alert(1)](https://e.com/i.png)',
    '<https://e.com/"onclick="alert(1)>',
    '```" onclick="alert(1)\nx\n```',
    "&lt;img src=x onerror=alert(1)&gt;",
    "&#60;script&#62;alert(1)&#60;/script&#62;",
    '| <img src=x onerror=alert(1)> |\n|---|\n| <iframe src="https://e.com"> |',
    '<math><mtext><table><mglyph><style><img src=x onerror="alert(1)">',
  ])("runs nothing: %s", (src) => {
    const elements = Array.from(render(src).querySelectorAll("*"));
    const handlers = elements
      .flatMap((element) => element.getAttributeNames())
      .filter((name) => name.startsWith("on") || ["style", "id", "name"].includes(name));

    expect(handlers).toEqual([]);
    expect(render(src).querySelector("script, iframe, style, svg, math, form")).toBeNull();
    expect(render(src).querySelector('img:not([src^="https://e.com"])')).toBeNull();
  });
});

describe("a note of the maximum length", () => {
  const LINE_NOTE = "a word and a **bold** one, then `code`\n";
  const LIMIT_MS = 3000;
  // jsdom under coverage on a CI runner is several times slower than a browser.
  const LIBRARIES_LIMIT_MS = 10_000;

  const fill = (piece: string) => piece.repeat(Math.floor(CONTENT_LIMIT / piece.length));

  it.each([
    ["ordinary text", LINE_NOTE],
    ["quotes", 'a "b '],
    ["quotes in nested emphasis", '**a "b** *c" d* '],
    ["arrows", "-> "],
    ["dollars", "$"],
    ["unclosed formulas", "$a "],
    ["unclosed formulas with emphasis", "$a *b* "],
    ["unclosed formulas and escaped dollars", "$a\\$"],
    ["formulas", "$a_1$ "],
    ["unclosed block formulas", "$$a\n"],
    ["unclosed block formulas in paragraphs", "$$a\n\n"],
    ["block formulas", "a\n$$x$$\n"],
    ["double dollars inside the lines", "a $$\n\n"],
    ["headings between paragraphs", "a\n# b\n"],
    ["paragraphs", "a\n\n"],
    ["emphasis without dollars", "*a* "],
    ["angle brackets", "<a "],
    ["spaces", "a" + " ".repeat(CONTENT_LIMIT / 2 - 1)],
    ["runs of spaces", " ".repeat(200) + "b"],
  ])("is rendered in linear time: %s", (_name, piece) => {
    const src = fill(piece);
    const startedAt = performance.now();

    parseMarkdown(src);

    expect(performance.now() - startedAt).toBeLessThan(LIMIT_MS);
  });

  it.each([
    ["short formulas", "$a_1$ "],
    ["formulas of a line", String.raw`$\int_0^\infty \frac{x^2}{\sqrt{1 + y}} dx = \mathbf{v}$ `],
    ["invalid formulas", String.raw`$\frac{1$ `],
    ["the longest formulas", `$$${"x_1 + ".repeat(300)}y$$\n\n`],
    ["code", "```python\n" + 'def f(x): return "a" + 1  # b\n'.repeat(20) + "```\n"],
    [
      "the longest code",
      "```cpp\n" + 'int f(int x) { return "a" + 1; } // b\n'.repeat(500) + "```\n",
    ],
  ])(
    "is rendered in time with the libraries: %s",
    (_name, piece) => {
      const src = fill(piece);
      const startedAt = performance.now();

      parseMarkdown(src, { formula: renderFormula, highlight: highlightCode });

      expect(performance.now() - startedAt).toBeLessThan(LIBRARIES_LIMIT_MS);
    },
    LIBRARIES_LIMIT_MS * 2,
  );
});
