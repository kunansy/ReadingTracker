import { Marked } from "marked";
import { describe, expect, it } from "vitest";

import { buildIndex, type IndexSign } from "./buildIndex";
import { createFormulaExtensions } from "./formula";

const lexer = new Marked({ extensions: createFormulaExtensions() });

function lexedFormulas(marked: string): string[] {
  const found: string[] = [];
  void lexer.walkTokens(lexer.lexer(marked.replace(/[|[\]]/g, "")), (token) => {
    if (token.type === "blockFormula" || token.type === "inlineFormula") {
      found.push(String(token.text));
    }
  });
  return found;
}

/** `[` and `]` stand for the selection, `|` for a caret. */
function parse(marked: string): { value: string; start: number; end: number } {
  if (marked.includes("|")) {
    const caret = marked.indexOf("|");
    return { value: marked.replace("|", ""), start: caret, end: caret };
  }
  return {
    value: marked.replace("[", "").replace("]", ""),
    start: marked.indexOf("["),
    end: marked.indexOf("]") - 1,
  };
}

function press(marked: string, sign: IndexSign = "^"): string | undefined {
  const { value, start, end } = parse(marked);
  const built = buildIndex(value, start, end, sign);
  if (!built) {
    return undefined;
  }
  const { value: next, start: from, end: to } = built;
  if (from === to) {
    return `${next.slice(0, from)}|${next.slice(from)}`;
  }
  return `${next.slice(0, from)}[${next.slice(from, to)}]${next.slice(to)}`;
}

describe("buildIndex", () => {
  it.each([
    ["the end of a word", "10[25] m", "$10^{[25]}$ m"],
    ["the middle of a word", "a 10[2]5", "a $10^{[2]}5$"],
    ["the start of a word", "[10]25", "$^{[10]}25$"],
    ["a word in Russian", "сила[тяги]", "$сила^{[тяги]}$"],
    ["several words", "x[a b]", "$x^{[a b]}$"],
  ])("raises the selection at %s", (_name, before, after) => {
    expect(press(before)).toBe(after);
    expect(lexedFormulas(after).filter((formula) => formula.includes("^{"))).toHaveLength(1);
  });

  it("lowers the selection", () => {
    expect(press("H[2]O", "_")).toBe("$H_{[2]}O$");
  });

  it.each([
    ["the word before it", "mass x|", "mass $x^{|}$"],
    ["the part of the word before it", "10|25", "$10^{|}25$"],
    ["nothing", "|", "$^{|}$"],
    ["a word after a price", "it costs $5 and x|", "it costs $5 and $x^{|}$"],
    ["a price", "$5|", "$$5^{|}$"],
    ["a word after an escaped dollar", String.raw`\$a x|`, String.raw`\$a $x^{|}$`],
    ["a word after a formula", "$a$ and x|", "$a$ and $x^{|}$"],
  ])("puts the caret into the index of %s", (_name, before, after) => {
    expect(press(before)).toBe(after);
    expect(lexedFormulas(after).filter((formula) => formula.includes("^{"))).toHaveLength(1);
  });

  it.each([
    ["(10[25])", "($10^{[25]}$)"],
    ["**10[25]**", "**$10^{[25]}$**"],
    ["«x|»", "«$x^{|}$»"],
    ["(n)|", "(n)$^{|}$"],
  ])("leaves the punctuation and the markup outside: %s", (before, after) => {
    expect(press(before)).toBe(after);
    expect(lexedFormulas(after).filter((formula) => formula.includes("^{"))).toHaveLength(1);
  });

  it.each([
    ["$10[25]$", "$10^{[25]}$"],
    ["$x|$", "$x^{|}$"],
    ["$a + x| = 1$ b", "$a + x^{|} = 1$ b"],
    ["$$\nx|\n$$", "$$\nx^{|}\n$$"],
    [String.raw`$\$ x|$`, String.raw`$\$ x^{|}$`],
    ["$$\n\\text{`a'} x[2]\n$$", "$$\n\\text{`a'} x^{[2]}\n$$"],
  ])("adds only the index inside a formula: %s", (before, after) => {
    expect(press(before)).toBe(after);
    expect(lexedFormulas(after).filter((formula) => formula.includes("^{"))).toHaveLength(1);
  });

  it.each([
    ["a line break", "x[a\nb]"],
    ["a backtick", "x[`a`]"],
    ["a dollar", "x[$a]"],
    ["a formula", "[$x$]"],
    ["a word an earlier dollar would pair with", "$5/x|"],
    ["the dollars of a formula", "$|$x$$"],
    ["a code span", "the `a[2]` b"],
    ["a block of code", "```python\na[2] = 1\n```"],
    ["the address of a link", "<https://e.com/x|>"],
  ])("changes nothing at %s", (_name, before) => {
    expect(press(before)).toBeUndefined();
  });
});
