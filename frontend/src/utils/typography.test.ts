// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { parseMarkdown } from "./parseMarkdown";

function render(src: string): HTMLDivElement {
  const host = document.createElement("div");
  host.innerHTML = parseMarkdown(src);
  return host;
}

const text = (src: string): string => render(src).textContent.trim();

describe("quotes", () => {
  it.each([
    ['"a"', "«a»"],
    ['say "a" and "b"', "say «a» and «b»"],
    ['"a **b** c"', "«a b c»"],
    ['**"a** b *c"*', "«a b c»"],
    ['~~"a~~ b"', "«a b»"],
    ['"a `b"` c"', '«a b" c»'],
  ])("pairs them inside one block: %s", (src, expected) => {
    expect(text(src)).toBe(expected);
  });

  it("leaves an inch mark and an unclosed one straight wherever they stand", () => {
    expect(text('Размер 5" и "кавычки" тут')).toBe('Размер 5" и «кавычки» тут');
    expect(text('"a and "b"')).toBe('"a and «b»');
    expect(text('f"a" x')).toBe('f"a" x');
  });

  it("pairs nested ones and those next to punctuation", () => {
    expect(text('"a "b" c"')).toBe("«a «b» c»");
    expect(text('("a!"), "глава 5".')).toBe("(«a!»), «глава 5».");
    expect(text('"a"-"b"')).toBe("«a»-«b»");
    expect(text('"a ("b") c"')).toBe("«a («b») c»");
    expect(text('"`a`" and "[b](https://e.com)"')).toBe("«a» and «b»");
  });

  it("leaves the last unpaired one straight", () => {
    expect(text('"a" and 5"')).toBe('«a» and 5"');
    expect(text('a 5" pipe')).toBe('a 5" pipe');
  });

  it("does not pair them across blocks", () => {
    expect(text('"a\n\nb"')).toBe('"a\nb"');
    expect(text('- "a\n- b"')).toBe('"a\nb"');
    expect(render('| "a | b" |\n|---|---|\n| "c" | d |').textContent.replace(/\s+/g, " ")).toBe(
      ' "a b" «c» d ',
    );
  });

  it("pairs them across the lines of one paragraph", () => {
    expect(text('"a\nb"')).toBe("«a\nb»");
    expect(text('a\n"b"')).toBe("a\n«b»");
  });

  it.each([
    ["a heading", '# "a"', "h1"],
    ["a list item", '- "a"', "li"],
    ["an item of a loose list", '- "a"\n\n- b', "li"],
    ["a nested list item", '- x\n  - "a"', "li li"],
    ["a block quote", '> "a"', "blockquote"],
    ["a table cell", '| x |\n|---|\n| "a" |', "td"],
  ])("replaces them in %s", (_name, src, selector) => {
    expect(render(src).querySelector(selector)?.textContent.trim()).toBe("«a»");
  });

  it("replaces them in the items of a task list", () => {
    expect(text('- [ ] "a"')).toBe("☐ «a»");
    expect(render('- [ ] "a"\n\n- [x] b').querySelector("li")?.textContent.trim()).toBe("☐ «a»");
  });

  it("leaves an escaped one straight and does not count it", () => {
    expect(text(String.raw`"a \" b"`)).toBe('«a " b»');
    expect(text(String.raw`\"a\"`)).toBe('"a"');
  });

  it("survives the marks of a search hit", () => {
    expect(text('"**a** b"')).toBe("«a b»");
    expect(text('**"a"**')).toBe("«a»");
    expect(text('"b **a**"')).toBe("«b a»");
    expect(render('"**a** b"').querySelector("strong")?.textContent).toBe("a");
  });
});

describe("arrows and dashes", () => {
  it.each([
    ["a -> b", "a → b"],
    ["a <- b", "a ← b"],
    ["a <-> b", "a ↔ b"],
    ["a -- b", "a — b"],
    ["a – b", "a — b"],
    ["a -> b -> c", "a → b → c"],
    ["a -- -> b", "a — → b"],
    ["a -> -> b", "a → → b"],
    ["**a** -> **b**", "a → b"],
    ["`a` -> `b`", "a → b"],
    ["a -> [b](https://example.com)", "a → b"],
  ])("replaces them between spaces: %s", (src, expected) => {
    expect(text(src)).toBe(expected);
  });

  it.each(["a->b", "a ->b", "a-> b", "a--b", "--flag", "a - b", "a --> b"])(
    "leaves %s as it is",
    (src) => {
      expect(text(src)).toBe(src);
    },
  );
});

describe("infinity", () => {
  it("replaces \\inf unless a letter follows", () => {
    expect(text(String.raw`from 0 to \inf`)).toBe("from 0 to ∞");
    expect(text(String.raw`(0, \inf)`)).toBe("(0, ∞)");
    expect(text(String.raw`\infty`)).toBe(String.raw`\infty`);
    expect(text(String.raw`\infимум`)).toBe(String.raw`\infимум`);
  });
});

describe("upper index", () => {
  const indexes = (src: string) =>
    Array.from(render(src).querySelectorAll("sup"), (sup) => sup.textContent);

  it.each([
    ["x^2 is a square", ["2"]],
    ["x^2 + y^2 = z^2 again", ["2", "2", "2"]],
    ["a^b^c d", ["b^c"]],
    ["x^2\nnext line", ["2"]],
    ["x^2\n\nnext paragraph", ["2"]],
    ["**x^2** and", ["2"]],
    ["- x^2\n- y^3", ["2", "3"]],
    ["x^2", ["2"]],
    ["> x^2", ["2"]],
    ["**x^2**", ["2"]],
  ])("is made of the rest of the word: %s", (src, expected) => {
    expect(indexes(src)).toEqual(expected);
  });

  it.each([
    ["**O(n^2)**", "<strong>O(n<sup>2</sup>)</strong>"],
    ["O(n^2) steps", "O(n<sup>2</sup>) steps"],
    ["(x^2)", "(x<sup>2</sup>)"],
    ["((x^2)).", "((x<sup>2</sup>))."],
    ["2^(n+1)", "2<sup>(n+1)</sup>"],
    ["(2^(n+1)), y", "(2<sup>(n+1)</sup>), y"],
    ["(x^1)(2))", "(x<sup>1)(2)</sup>)"],
    ["x^f(a.b)", "x<sup>f(a.b)</sup>"],
    ['"x^2".', "«x<sup>2</sup>»."],
    ['a x^2" b', 'a x<sup>2</sup>" b'],
    ["x^2, y", "x<sup>2</sup>, y"],
    ["x^2, y^3; z", "x<sup>2</sup>, y<sup>3</sup>; z"],
    ["E=mc^2.", "E=mc<sup>2</sup>."],
    ["x^2…", "x<sup>2</sup>…"],
    ["x^2.5 y", "x<sup>2.5</sup> y"],
    ["x^&lt; y", "x<sup>&lt;</sup> y"],
    ["x^&alpha;.", "x<sup>α</sup>."],
    ["x^&alpha;; y", "x<sup>α</sup>; y"],
  ])("leaves the punctuation after it outside: %s", (src, expected) => {
    expect(render(src).querySelector("p")?.innerHTML).toBe(expected);
  });

  it.each(["x^.", "(x^) y", "x^ 2", "^2 x", "`x^2 ` y", String.raw`x\^2 y`, "x^2**b** c"])(
    "is not made of %s",
    (src) => {
      expect(indexes(src)).toEqual([]);
    },
  );

  it("keeps the text of the note inert", () => {
    const host = render("x^<img/src=x/onerror=alert(1)> y");

    expect(host.querySelector("img")).toBeNull();
    expect(host.querySelector("sup")?.textContent).toBe("<img/src=x/onerror=alert(1)>");
  });
});

describe("text without typography", () => {
  const SAMPLE = String.raw`"a" -> b -- x^2 \inf c`;

  it("is the inline code", () => {
    expect(text(`\`${SAMPLE}\``)).toBe(SAMPLE);
  });

  it.each([
    ["fenced", `\`\`\`python\n${SAMPLE}\n\`\`\``],
    ["quoted", `> \`\`\`\n> ${SAMPLE}\n> \`\`\``],
  ])("is the %s code block", (_name, src) => {
    expect(render(src).querySelector("pre code")?.textContent.trim()).toBe(SAMPLE);
  });

  it("is a formula", () => {
    expect(text(String.raw`$"a" -> b^2 \inf c$`)).toBe(String.raw`$"a" -> b^2 \inf c$`);
  });

  it("is a link, its address and its title", () => {
    const link = render('[a "b" -> c](https://example.com/?q="x" "t -> u")').querySelector("a");

    expect(link?.textContent ?? "").toContain('"b" -> c');
    expect(render("<https://example.com/a--b>").querySelector("a")?.getAttribute("href")).toBe(
      "https://example.com/a--b",
    );
  });

  it("is the text of an image", () => {
    expect(render('![a "b" -> c](https://e.com/i.png)').querySelector("img")?.alt).toBe(
      'a "b" -> c',
    );
  });
});

it("does not capitalize the first letter", () => {
  expect(text("abc")).toBe("abc");
});
