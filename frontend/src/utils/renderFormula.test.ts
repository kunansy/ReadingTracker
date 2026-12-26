// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import migratedFormulas from "../../../tests/fixtures/migrated_formulas.json";
import { parseMarkdown } from "./parseMarkdown";
import { MAX_FORMULA_LENGTH, renderFormula } from "./renderFormula";

function render(src: string): HTMLDivElement {
  const host = document.createElement("div");
  host.innerHTML = parseMarkdown(src, { formula: renderFormula });
  return host;
}

const mathText = (tex: string): string | undefined =>
  render(`$${tex}$`).querySelector("math")?.textContent;

describe("a formula", () => {
  it("is rendered to MathML without its source", () => {
    const host = render("the $a^2$ and $$b$$ inline");

    expect(host.querySelectorAll("p > span.formula math")).toHaveLength(2);
    expect(host.querySelector("msup")?.textContent).toBe("a2");
    expect(host.querySelector("annotation")).toBeNull();
    expect(host.textContent.trim()).toBe("the a2 and b inline");
  });

  it("is large only between double dollars", () => {
    const host = render("$a$ and $$b$$\n\n$$\nc\n$$");
    const displays = Array.from(host.querySelectorAll("math"), (math) =>
      math.getAttribute("display"),
    );

    expect(displays).toEqual([null, "block", "block"]);
    expect(host.querySelectorAll("p > span.formula--display")).toHaveLength(1);
    expect(host.querySelectorAll(":scope > div.formula--display")).toHaveLength(1);
  });

  it.each(migratedFormulas)("of the migration is rendered: %s", (formula) => {
    const host = render(formula);

    expect(host.querySelectorAll("math")).toHaveLength(1);
    expect(host.textContent).not.toMatch(/[\\$]/);
  });
});

describe("nothing is lost", () => {
  it.each([
    [String.raw`a \bmod b`, "amodb"],
    [String.raw`\overset{a}{b}`, "ba"],
    [String.raw`\overset{def}{=}`, "=def"],
    [String.raw`\stackrel{f}{=}`, "=f"],
    [String.raw`\underset{n}{\max}`, "maxn"],
    [String.raw`\mathop{a}`, "a"],
    [String.raw`\varinjlim`, "lim→"],
  ])("of %s", (tex, expected) => {
    expect(mathText(tex)?.replace(/[\s\u2061]/g, "")).toBe(expected);
  });
});

describe("the spacing", () => {
  it("around \\bmod is kept", () => {
    const spaces = Array.from(render(String.raw`$a \bmod b$`).querySelectorAll("mspace"));

    expect(spaces.map((space) => space.getAttribute("width"))).toEqual(["0.22em", "0.22em"]);
  });

  it.each([
    [String.raw`n \log n`, "log", "0.1667em", "0.1667em"],
    [String.raw`\ln 2`, "ln", "0em", "0.1667em"],
    [String.raw`x = \ln 2`, "ln", "0em", "0.1667em"],
    [String.raw`(n) \ln 2`, "ln", "0.1667em", "0.1667em"],
    [String.raw`\operatorname{softmax} x`, "softmax", "0em", "0.1667em"],
    [String.raw`\sin(x)`, "sin", "0em", "0em"],
  ])("around the function name in %s", (tex, name, before, after) => {
    const operator = Array.from(render(`$${tex}$`).querySelectorAll("mo")).find(
      (mo) => mo.textContent === name,
    );

    expect(operator?.getAttribute("lspace")).toBe(before);
    expect(operator?.getAttribute("rspace")).toBe(after);
  });

  it.each([String.raw`\log_2 n`, String.raw`\sin^2 x`])("inside %s is not changed", (tex) => {
    expect(render(`$${tex}$`).querySelector("mo[lspace], mspace")).toBeNull();
  });
});

it.each([
  String.raw`\left| \frac{1}{2} \right|`,
  String.raw`\left\| x \right\|`,
  String.raw`\begin{vmatrix} a & b \\ c & d \end{vmatrix}`,
  String.raw`\left( A \middle| B \right)`,
])("the bars of %s grow with the content", (tex) => {
  const bars = Array.from(render(`$${tex}$`).querySelectorAll("mo")).filter((mo) =>
    /[|∣∥]/.test(mo.textContent),
  );

  expect(bars.length).toBeGreaterThan(0);
  for (const bar of bars) {
    expect(bar.getAttribute("stretchy")).toBe("true");
    expect(bar.getAttribute("symmetric")).toBe("true");
  }
});

it("the bars of a fraction are as high as its brackets, in WebKit too", () => {
  const minSize = (tex: string) => render(`$${tex}$`).querySelector("mo")?.getAttribute("minsize");

  expect(minSize(String.raw`\left| \frac{1}{2} \right|`)).toBe("1.9em");
  expect(minSize(String.raw`\left| x \right|`)).toBeNull();
});

it.each([String.raw`\hat{y}`, String.raw`\varinjlim`, String.raw`\underbrace{abc}`])(
  "the mark above or below in %s has no spaces around it",
  (tex) => {
    const mark = render(`$${tex}$`).querySelector("mover > mo, munder > mo");

    expect(mark?.getAttribute("lspace")).toBe("0em");
    expect(mark?.getAttribute("rspace")).toBe("0em");
  },
);

it("only a wide hat stretches", () => {
  const isStretchy = (tex: string) =>
    render(`$${tex}$`).querySelector("mover > mo")?.getAttribute("stretchy");

  expect(isStretchy(String.raw`\hat{x}`)).toBe("false");
  expect(isStretchy(String.raw`\widehat{abc}`)).toBe("true");
});

describe("the letters", () => {
  it.each([
    [String.raw`\mathbb{R}`, "ℝ"],
    [String.raw`\mathbb{E}`, "𝔼"],
    [String.raw`\mathbf{v}`, "𝐯"],
    [String.raw`\mathbf{12}`, "𝟏𝟐"],
    [String.raw`\mathcal{H}`, "ℋ"],
    [String.raw`\mathcal{A}`, "𝒜"],
    [String.raw`\mathfrak{g}`, "𝔤"],
    [String.raw`\mathsf{A}`, "𝖠"],
    [String.raw`\mathtt{x}`, "𝚡"],
    [String.raw`\boldsymbol{x}`, "𝒙"],
    [String.raw`\boldsymbol{\alpha}`, "𝜶"],
    [String.raw`\mathbf{\Gamma}`, "𝚪"],
  ])("of %s are the characters of its style", (tex, expected) => {
    expect(mathText(tex)).toBe(expected);
    expect(render(`$${tex}$`).querySelector("[mathvariant]")).toBeNull();
  });

  it("stay upright in \\mathrm", () => {
    expect(
      render(String.raw`$\mathrm{d}$`)
        .querySelector("mi")
        ?.getAttribute("mathvariant"),
    ).toBe("normal");
  });

  it.each([
    [String.raw`\textbf{bold}`, "bold", "bold"],
    [String.raw`\textbf{жирный<b>}`, "жирный<b>", "bold"],
    [String.raw`\textit{it}`, "it", "italic"],
    [String.raw`\texttt{x}`, "x", "monospace"],
  ])("of the text %s are styled by a class", (tex, text, variant) => {
    const host = render(`$${tex}$`);
    const styled = Array.from(host.querySelectorAll(`mtext.formula__${variant}`));

    expect(styled.map((token) => token.textContent).join("")).toBe(text);
    expect(host.querySelector("[mathvariant]")).toBeNull();
  });
});

describe("the source is shown", () => {
  it.each([
    ["an invalid formula", String.raw`$\frac{1$`],
    ["an unknown command", String.raw`$\unknown x$`],
    ["a double index", "$a^1^2$"],
    ["a definition", String.raw`$\def\a{x}\a$`],
    ["a new command", String.raw`$\newcommand{\a}{x}\a$`],
    ["an assignment", String.raw`$\let\a=b \a$`],
    ["a global definition", String.raw`$\global\def\a{x}$`],
    ["a link", String.raw`$\href{https://e.com}{x}$`],
    ["an address", String.raw`$\url{https://e.com}$`],
    ["an image", String.raw`$\includegraphics{https://e.com/i.png}$`],
    ["an HTML class", String.raw`$\htmlClass{x}{y}$`],
    ["an HTML style", String.raw`$\htmlStyle{color:red}{y}$`],
    ["a raised box", String.raw`$\raisebox{100em}{x}$`],
    ["a definition after \\verb", String.raw`$\verb\x\\def\a{xy}\a\a$`],
    ["a raised box after \\verb", String.raw`$\verb\x\\raisebox{100em}{x}$`],
    ["endless macros", `$${"\\iff ".repeat(389)}x$`],
    ["a character XML does not allow", "$\\text{\uFFFE}$"],
    ["fractions nested too deep", `$${"\\frac{".repeat(9)}x${"}{y}".repeat(9)}$`],
    ["boxes nested too deep", `$${"\\boxed{".repeat(41)}x${"}".repeat(41)}$`],
  ])("of %s", (_name, src) => {
    const host = render(src);

    expect(host.querySelector("math")).toBeNull();
    expect(host.querySelector(".formula")?.textContent).toBe(src);
    expect(host.querySelector(".formula--display")).toBeNull();
  });

  it("of a formula that is too long", () => {
    const longest = "x".repeat(MAX_FORMULA_LENGTH);

    expect(render(`$${longest}$`).querySelector("math")).not.toBeNull();
    expect(render(`$${longest}x$`).querySelector("math")).toBeNull();
  });
});

it.each([
  ["eight fractions", "\\frac{".repeat(8) + "x" + "}{y}".repeat(8)],
  [
    "a matrix of fractions in cases",
    String.raw`\begin{aligned} f &= \begin{cases} \begin{pmatrix} \frac{1}{1 + \frac{1}{x_1^2}} & \sqrt{\frac{a}{b}} \end{pmatrix} & x > 0 \\ 0 \end{cases} \end{aligned}`,
  ],
])("%s are not nested too deep", (_name, tex) => {
  expect(render(`$$${tex}$$`).querySelector("math")).not.toBeNull();
});

it("limits the size of a box", () => {
  const box = render(String.raw`$\rule{900em}{900em}$`).querySelector("mspace");

  expect(box?.getAttribute("width")).toBe("20em");
  expect(box?.getAttribute("height")).toBe("20em");
});

it.each([
  String.raw`\left( a \right)`,
  String.raw`\begin{aligned} a &= b \\def &= c \end{aligned}`,
  String.raw`\LaTeX`,
])("renders %s, which only looks like a refused command", (tex) => {
  expect(render(`$$${tex}$$`).querySelector("math")).not.toBeNull();
});

it("keeps the attributes the stylesheet reads", () => {
  const host = render(
    String.raw`$$\begin{aligned}a&=b\end{aligned} \boxed{x} \begin{cases}a&b\end{cases}$$`,
  );
  const alignments = Array.from(host.querySelectorAll("mtable"), (table) =>
    table.getAttribute("columnalign"),
  );

  expect(alignments).toEqual(["right left", "left left"]);
  expect(host.querySelector("menclose")?.getAttribute("notation")).toBe("box");
});

it.each([
  "$<img src=x onerror=alert(1)>$",
  String.raw`$\text{<img src=x onerror=alert(1)>}$`,
  String.raw`$\text{</mtext><script>alert(1)</script>}$`,
  String.raw`$$\text{<style><img src=x onerror=alert(1)></style>}$$`,
  String.raw`$\textbf{&lt;script&gt;alert(1)&lt;/script&gt;}$`,
  String.raw`$\color{red;background:url(x)}{x}$`,
  String.raw`$\href{javascript:alert(1)}{x}$`,
])("runs nothing: %s", (src) => {
  const elements = Array.from(render(src).querySelectorAll("*"));
  const names = elements.flatMap((element) => element.getAttributeNames());

  expect(names.filter((name) => /^on|^(style|id|name|href|src|xlink)/.test(name))).toEqual([]);
  expect(render(src).querySelector("img, script, style, a")).toBeNull();
});
