// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { highlightCode, MAX_CODE_LENGTH } from "./highlightCode";
import { parseMarkdown } from "./parseMarkdown";

function render(src: string): HTMLDivElement {
  const host = document.createElement("div");
  host.innerHTML = parseMarkdown(src, { highlight: highlightCode });
  return host;
}

const block = (language: string, code: string): string => `\`\`\`${language}\n${code}\n\`\`\``;

describe("a code block", () => {
  it.each([
    ["python", "def f(): return 1", "def"],
    ["rust", "fn main() {}", "fn"],
    ["cpp", "return 1;", "return"],
    ["c++", "return 1;", "return"],
    ["**python**", "def f(): return 1", "def"],
    ["**c**++", "return 1;", "return"],
    ["Python title", "def f(): return 1", "def"],
    ["latex", String.raw`\frac{1}{2}`, String.raw`\frac`],
  ])("in %s is highlighted", (language, code, keyword) => {
    const host = render(block(language, code));

    expect(host.querySelector(".hljs-keyword")?.textContent).toBe(keyword);
    expect(host.querySelector("pre code")?.textContent).toBe(`${code}\n`);
  });

  it.each([
    ["without a language", ""],
    ["in an unknown language", "brainfuck"],
    ["in a language named like a property", "constructor"],
  ])("%s stays plain", (_name, language) => {
    const host = render(block(language, "def f(): return 1"));

    expect(host.querySelector("pre code")?.textContent).toBe("def f(): return 1\n");
    expect(host.querySelector("pre code *")).toBeNull();
  });

  it("that is too long stays plain", () => {
    const line = "x = 1\n";
    const code = line.repeat(Math.ceil(MAX_CODE_LENGTH / line.length) + 1);
    const host = render(block("python", code));

    expect(host.querySelector("pre code span")).toBeNull();
  });

  it("with a run of characters that would hang the highlighter stays plain", () => {
    expect(highlightCode(`${"0".repeat(1000)}x`, "python")).toBeUndefined();
    expect(highlightCode(`${"0".repeat(900)}x`, "python")).toBeDefined();
  });

  it("keeps its size when it ends with a blank line", () => {
    const src = block("python", "x = 1\n");
    const plain = document.createElement("div");
    plain.innerHTML = parseMarkdown(src);

    expect(render(src).textContent).toBe(plain.textContent);
  });

  it("shows the HTML in it as text", () => {
    const code = '</code><img src=x onerror="alert(1)"><script>alert(1)</script>&lt;';
    const host = render(block("python", code));

    expect(host.querySelector("img, script")).toBeNull();
    expect(host.querySelector("pre code")?.textContent).toBe(`${code}\n`);
  });
});
