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

  it("survives the bold inside and around the quotes", () => {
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

it.each(["x^2 is a square", "**O(n^2)**", String.raw`from 0 to \inf`])(
  "leaves the indexes and the infinity to formulas: %s",
  (src) => {
    expect(render(src).querySelector("sup")).toBeNull();
    expect(text(src)).toBe(src.replaceAll("**", ""));
  },
);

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
