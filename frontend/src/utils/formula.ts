import type { TokenizerAndRendererExtension, Tokens } from "marked";

const INLINE_DELIMITER = "$";
const DISPLAY_DELIMITER = "$$";
const BLOCK_OPENER = /^ {0,3}\$\$/;
const BLANK_LINE = /\n[ \t]*\n/;
const REST_OF_LINE = /[^\n]*/y;
// A line that ends a paragraph without a blank line before it.
const PARAGRAPH_END =
  /^(?:\s*$| {0,3}(?:#{1,6}(?:\s|$)|>|`{3}|~{3}|[-*+](?:\s|$)|1[.)]\s|<[/a-z!?]|(?:=+|-+)\s*$))/i;

const HTML_ENTITIES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

const escapeHtml = (text: string): string =>
  text.replace(/[&<>"']/g, (char) => HTML_ENTITIES[char] ?? char);

const renderSource = (source: string): string => escapeHtml(source).replace(/\n/g, "<br>\n");

/**
 * The next unescaped delimiter, -1 when there is none before a character of `stops`. Only this one
 * may close a formula: a search for a better one would be quadratic on a text full of dollars.
 */
function findCloser(src: string, from: number, delimiter: string, stops: string): number {
  for (let i = from; i < src.length; i += 1) {
    if (src.startsWith(delimiter, i)) {
      return i;
    }
    if (stops.includes(src.charAt(i))) {
      return -1;
    }
    if (src[i] === "\\") {
      i += 1;
    }
  }
  return -1;
}

function findDisplayFormulaEnd(src: string, at: number): number | undefined {
  const start = at + DISPLAY_DELIMITER.length;
  const closer = findCloser(src, start, DISPLAY_DELIMITER, "`");
  if (closer === -1 || src.slice(start, closer).trim() === "") {
    return undefined;
  }
  return closer + DISPLAY_DELIMITER.length;
}

/** The end of the formula opened by the dollar at `at`. A backtick ends the search: code wins. */
export function findInlineFormulaEnd(src: string, at: number): number | undefined {
  if (src.startsWith(DISPLAY_DELIMITER, at)) {
    return findDisplayFormulaEnd(src, at);
  }
  const start = at + INLINE_DELIMITER.length;
  if (!/\S/.test(src.charAt(start))) {
    return undefined;
  }
  const closer = findCloser(src, start, INLINE_DELIMITER, "\n`");
  if (closer === -1 || /\s/.test(src.charAt(closer - 1))) {
    return undefined;
  }
  const end = closer + INLINE_DELIMITER.length;
  return /\d/.test(src.charAt(end)) ? undefined : end;
}

/** The source of the block formula the text starts with. */
function matchBlockFormula(src: string): string | undefined {
  const opener = BLOCK_OPENER.exec(src)?.[0];
  if (opener === undefined) {
    return undefined;
  }
  const closer = findCloser(src, opener.length, DISPLAY_DELIMITER, "");
  if (closer === -1) {
    return undefined;
  }
  const body = src.slice(opener.length, closer);
  REST_OF_LINE.lastIndex = closer + DISPLAY_DELIMITER.length;
  const rest = REST_OF_LINE.exec(src)?.[0] ?? "";
  if (body.trim() === "" || BLANK_LINE.test(body) || rest.trim() !== "") {
    return undefined;
  }
  return src.slice(0, closer + DISPLAY_DELIMITER.length + rest.length);
}

/** Where a block formula interrupts the paragraph the text starts with. */
export function findBlockFormula(src: string): number | undefined {
  let lineEnd = src.indexOf("\n");
  while (lineEnd !== -1) {
    const lineStart = lineEnd + 1;
    lineEnd = src.indexOf("\n", lineStart);
    const line = src.slice(lineStart, lineEnd === -1 ? src.length : lineEnd);
    if (PARAGRAPH_END.test(line)) {
      return undefined;
    }
    if (BLOCK_OPENER.test(line) && matchBlockFormula(src.slice(lineStart)) !== undefined) {
      return lineStart;
    }
  }
  return undefined;
}

/** Hides the formulas from the search for emphasis: `*` and `_` inside them are not Markdown. */
export function hideFormulas(src: string): string {
  const parts: string[] = [];
  let copied = 0;
  let at = src.indexOf(INLINE_DELIMITER);
  while (at !== -1) {
    const end = findInlineFormulaEnd(src, at);
    if (end !== undefined) {
      parts.push(src.slice(copied, at + 1), "a".repeat(end - at - 2));
      copied = end - 1;
    }
    at = src.indexOf(INLINE_DELIMITER, end ?? at + 1);
  }
  return parts.join("") + src.slice(copied);
}

const blockFormula: TokenizerAndRendererExtension = {
  name: "blockFormula",
  level: "block",
  start: findBlockFormula,
  tokenizer(src): Tokens.Generic | undefined {
    const raw = matchBlockFormula(src);
    return raw === undefined ? undefined : { type: "blockFormula", raw, text: raw.trim() };
  },
  renderer: ({ text }) => `<p>${renderSource(String(text))}</p>\n`,
};

const inlineFormula: TokenizerAndRendererExtension = {
  name: "inlineFormula",
  level: "inline",
  start(src) {
    const at = src.indexOf(INLINE_DELIMITER);
    return at === -1 ? undefined : at;
  },
  tokenizer(src): Tokens.Generic | undefined {
    if (!src.startsWith(INLINE_DELIMITER)) {
      return undefined;
    }
    const end = findInlineFormulaEnd(src, 0);
    return end === undefined ? undefined : { type: "inlineFormula", raw: src.slice(0, end) };
  },
  renderer: ({ raw }) => renderSource(raw),
};

/** Recognises `$…$` and `$$…$$` and shows their source as it is written. */
export const formulaExtensions: TokenizerAndRendererExtension[] = [blockFormula, inlineFormula];
