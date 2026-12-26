// @vitest-environment jsdom
import { Marked } from "marked";
import { describe, expect, it } from "vitest";

import formulaCases from "../../../tests/fixtures/formulas.json";
import { findBlockFormula, findFormulaEnd, formulaExtensions, hideFormulas } from "./formula";
import { parseMarkdown } from "./parseMarkdown";

const lexer = new Marked({ breaks: true, extensions: formulaExtensions });

/** The formulas of the text as the lexer finds them, the block ones too. */
function lexedFormulas(src: string): string[] {
  const found: string[] = [];
  void lexer.walkTokens(lexer.lexer(src), (token) => {
    if (token.type === "blockFormula" || token.type === "inlineFormula") {
      found.push(token.raw.trim());
    }
  });
  return found;
}

function render(src: string): HTMLDivElement {
  const host = document.createElement("div");
  host.innerHTML = parseMarkdown(src);
  return host;
}

const text = (src: string): string => render(src).textContent.trim();

/** The formulas of the text, by the rules of the inline ones. */
function formulas(src: string): string[] {
  const found: string[] = [];
  let at = src.indexOf("$");
  while (at !== -1) {
    const end = findFormulaEnd(src, at);
    if (end !== undefined) {
      found.push(src.slice(at, end));
    }
    at = src.indexOf("$", end ?? at + 1);
  }
  return found;
}

describe("inline formula", () => {
  it.each([
    ["the mass $m$ and $E = mc^2$.", ["$m$", "$E = mc^2$"]],
    ["it costs $5 and $x$ is a variable", ["$x$"]],
    [String.raw`$\$5 + x$`, [String.raw`$\$5 + x$`]],
    ["a $$x + y$$ b", ["$$x + y$$"]],
    ["a $$x\n+ y$$ b", ["$$x\n+ y$$"]],
    ["($n$)", ["$n$"]],
  ])("is found in %s", (src, expected) => {
    expect(formulas(src)).toEqual(expected);
  });

  it.each([
    "$5 and $10",
    "$5-$10",
    "$ x$",
    "$x $",
    "$x$5",
    "$x\ny$",
    "$$",
    "$$$$",
    "$$  $$",
    "a $ b",
    "$a `b$` c",
  ])("is not found in %s", (src) => {
    expect(formulas(src)).toEqual([]);
  });

  it("shows its source, whatever Markdown would make of it", () => {
    const host = render("so $a_1 * b_2 * c$ and *$x*y$ em*");

    expect(host.textContent.trim()).toBe("so $a_1 * b_2 * c$ and $x*y$ em");
    expect(host.querySelectorAll("em")).toHaveLength(1);
    expect(host.querySelector("em")?.textContent).toBe("$x*y$ em");
  });

  it("keeps the emphasis next to it", () => {
    const host = render("**note** $a*b$ *x*, *$y$*");

    expect(host.querySelector("strong")?.textContent).toBe("note");
    expect(Array.from(host.querySelectorAll("em"), (em) => em.textContent)).toEqual(["x", "$y$"]);
  });

  it("keeps the backslashes of its source", () => {
    const src = String.raw`$\{a\} \\ \infty$`;

    expect(text(src)).toBe(src);
  });

  it("is not opened by an escaped dollar", () => {
    const host = render(String.raw`\$a *b* c\$`);

    expect(host.textContent.trim()).toBe("$a b c$");
    expect(host.querySelector("em")?.textContent).toBe("b");
  });

  it("leaves prices alone", () => {
    expect(text("$5 and *$10*")).toBe("$5 and $10");
    expect(render("$5 and *$10*").querySelector("em")?.textContent).toBe("$10");
  });

  it("does not reach into code", () => {
    expect(render("`$x$` and $a `b$` c").querySelectorAll("code")).toHaveLength(2);
    expect(render("```\n$$\n*x*\n$$\n```").querySelector("pre code")?.textContent).toBe(
      "$$\n*x*\n$$\n",
    );
  });

  it("does not run what it holds", () => {
    const host = render("$<img src=x onerror=alert(1)>$ and $$<script>alert(1)</script>$$");

    expect(host.querySelector("img, script")).toBeNull();
    expect(host.textContent).toContain("$<img src=x onerror=alert(1)>$");
  });
});

describe("block formula", () => {
  it.each([
    ["one line", "$$x + y$$"],
    ["several lines", "$$\nx * y * z\n- 1\n# 2\n= 3\n$$"],
    ["markup-like text", '$$\n<b>x</b> & "y" -> z\n$$'],
  ])("shows the source of %s", (_name, src) => {
    const host = render(src);

    expect(host.children).toHaveLength(1);
    expect(host.firstElementChild?.tagName).toBe("P");
    expect(text(src)).toBe(src);
  });

  it("ends the paragraph before it and starts one after it", () => {
    const host = render("before\n$$\n- x\n$$\nafter");

    expect(Array.from(host.children, (child) => child.textContent)).toEqual([
      "before",
      "$$\n- x\n$$",
      "after",
    ]);
  });

  it("leaves the underlined headings around it alone", () => {
    const host = render("Title\n===\nbefore\n$$\nx\n===\ny\n$$\nNext\n---");

    expect(Array.from(host.children, (child) => child.tagName)).toEqual(["H1", "P", "P", "H2"]);
  });

  it("works in a quote and in a list", () => {
    expect(render("> $$\n> - x\n> $$").querySelector("blockquote")?.textContent.trim()).toBe(
      "$$\n- x\n$$",
    );
    expect(render("- a\n  $$\n  x\n  $$").querySelector("li")?.textContent).toContain("$$\nx\n$$");
  });

  it.each(["$$\nunclosed *x*", "$$\na\n\n*b*\n$$", "$$x$$ *is* it"])("is not made of %j", (src) => {
    expect(render(src).querySelector("em")).not.toBeNull();
  });

  it("is not made of the delimiters alone", () => {
    const host = render("$$\n\n$$");

    expect(Array.from(host.children, (child) => child.textContent)).toEqual(["$$", "$$"]);
  });
});

describe("hideFormulas", () => {
  it("keeps the length and hides the delimiters of the emphasis", () => {
    const src = "*a $x*y$ b* $5 $$p_q$$";

    expect(hideFormulas(src)).toBe("*a $aaa$ b* $5 $aaaaa$");
  });
});

// tests/unit/notes/test_text.py reads the same cases.
describe("the formulas the backend finds too", () => {
  it.each(formulaCases)("are found in $src", ({ src, formulas: expected }) => {
    expect(lexedFormulas(src)).toEqual(expected);
  });
});

describe("findBlockFormula", () => {
  it("finds a formula on a line of a paragraph", () => {
    expect(findBlockFormula("a\nb\n$$x$$")).toBe(4);
  });

  it.each([
    ["a blank line", ""],
    ["a heading", "# b"],
    ["a quote", "> b"],
    ["a fence of ticks", "```"],
    ["a fence of tildes", "~~~"],
    ["a bullet", "- b"],
    ["the first ordered item", "1. b"],
    ["a tag", "<b>"],
    ["an underline", "==="],
    ["a rule", "---"],
  ])("does not look past %s", (_name, line) => {
    expect(findBlockFormula(`a\n${line}\n$$x$$`)).toBeUndefined();
  });

  it("looks past an ordered item that is not the first", () => {
    expect(findBlockFormula("a\n2. b\n$$x$$")).toBe(7);
  });
});

describe("hideFormulas", () => {
  const pieces = ["$", "$$", "a", " ", "*", "`", "\\", "\n", "5"];
  const samples = pieces.flatMap((first) =>
    pieces.flatMap((second) =>
      pieces.flatMap((third) => pieces.map((fourth) => first + second + third + fourth)),
    ),
  );

  it("keeps the length and whatever is outside the formulas", () => {
    for (const src of samples) {
      const hidden = hideFormulas(src);

      expect(hidden).toHaveLength(src.length);
      expect(hidden.replace(/a/g, "")).toBe(
        [...src].filter((char, i) => hidden[i] === char && char !== "a").join(""),
      );
    }
  });
});
