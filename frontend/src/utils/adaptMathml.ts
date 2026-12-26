import { styleToken } from "./mathVariants";

const MATHML_NAMESPACE = "http://www.w3.org/1998/Math/MathML";

// Every level of fractions doubles the layout time in WebKit; deep boxes are slow in Chromium.
const MAX_FRACTION_DEPTH = 8;
const MAX_DEPTH = 40;

const FUNCTION_APPLICATION = "\u2061";
const THIN_SPACE = "0.1667em";
const NO_SPACE = "0em";
const CLOSING_BRACKETS = [")", "]", "}"];
const BARS = ["|", "∣", "∥"];

function createElement(tag: string, attributes: Record<string, string> = {}): Element {
  const element = document.createElementNS(MATHML_NAMESPACE, tag);
  for (const [name, value] of Object.entries(attributes)) {
    element.setAttribute(name, value);
  }
  return element;
}

/** KaTeX puts the formula into <semantics>, next to its TeX source. */
function dropSource(math: Element): void {
  const formula = math.querySelector(":scope > semantics > :first-child");
  if (formula) {
    math.replaceChildren(formula);
  }
}

function isTooDeep(element: Element, depth = 0, fractions = 0): boolean {
  const fractionDepth = element.localName === "mfrac" ? fractions + 1 : fractions;
  if (depth > MAX_DEPTH || fractionDepth > MAX_FRACTION_DEPTH) {
    return true;
  }
  return Array.from(element.children).some((child) => isTooDeep(child, depth + 1, fractionDepth));
}

/** The HTML parser takes the elements in <mi> and <mo> for HTML, and the sanitizer drops them. */
function turnIntoRow(element: Element): void {
  if (!["mi", "mo"].includes(element.localName) || element.children.length === 0) {
    return;
  }
  const row = createElement("mrow");
  row.append(...element.childNodes);
  for (const [side, place] of [
    ["lspace", "prepend"],
    ["rspace", "append"],
  ] as const) {
    const width = element.getAttribute(side);
    if (width) {
      row[place](createElement("mspace", { width }));
    }
  }
  element.replaceWith(row);
}

const isOperator = (element: Element): boolean => element.localName === "mo";

/** Without a space "log n" reads as "logn". The name in the base of an index stays as it is. */
function spaceFunctionName(application: Element): void {
  const name = application.previousElementSibling;
  const argument = application.nextElementSibling;
  if (application.textContent !== FUNCTION_APPLICATION || name?.localName !== "mi" || !argument) {
    return;
  }
  const before = name.previousElementSibling;
  const isSpaced = before && (!isOperator(before) || CLOSING_BRACKETS.includes(before.textContent));
  const operator = createElement("mo", {
    lspace: isSpaced ? THIN_SPACE : NO_SPACE,
    rspace: isOperator(argument) ? NO_SPACE : THIN_SPACE,
  });
  operator.textContent = name.textContent;
  application.remove();
  name.replaceWith(operator);
}

/** Unlike the brackets, a bar does not grow by itself; WebKit needs `symmetric` too. */
function stretchBar(element: Element): void {
  if (element.getAttribute("fence") !== "true" || !BARS.includes(element.textContent)) {
    return;
  }
  element.setAttribute("stretchy", "true");
  element.setAttribute("symmetric", "true");
  if (element.parentElement?.querySelector("mfrac, mtable")) {
    // WebKit has no bar between this height and the one of a letter.
    element.setAttribute("minsize", "1.9em");
  }
}

/** WebKit leaves the spaces and the stretching of an arrow or a hat out of the formula's width. */
function fixMark(element: Element): void {
  if (!element.matches("mover > mo:nth-child(2), munder > mo:nth-child(2)")) {
    return;
  }
  element.setAttribute("lspace", NO_SPACE);
  element.setAttribute("rspace", NO_SPACE);
  if (!element.hasAttribute("stretchy")) {
    element.setAttribute("stretchy", "false");
  }
}

/**
 * Makes the MathML of KaTeX look right in Chromium and WebKit and survive the sanitizer. Undefined
 * when it is not XML or is nested so deep that the page would freeze.
 */
export function adaptMathml(katexHtml: string): string | undefined {
  const parsed = new DOMParser().parseFromString(katexHtml, "application/xml");
  const math = parsed.querySelector("math");
  if (!math || parsed.querySelector("parsererror")) {
    return undefined;
  }
  dropSource(math);
  if (isTooDeep(math)) {
    return undefined;
  }
  const elements = Array.from(math.querySelectorAll("*"));
  elements.forEach(turnIntoRow);
  elements.forEach(spaceFunctionName);
  elements.forEach(stretchBar);
  elements.forEach(fixMark);
  elements.forEach(styleToken);
  return new XMLSerializer().serializeToString(math);
}
