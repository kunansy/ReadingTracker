import katex, { type KatexOptions } from "katex";

import { adaptMathml } from "./adaptMathml";
import type { FormulaRenderer } from "./formula";

export const MAX_FORMULA_LENGTH = 2000;

const COMMAND = /\\([a-zA-Z@]+|[^])/g;
const REFUSED_COMMANDS: ReadonlySet<string> = new Set([
  // `maxExpand` counts the uses of a macro, not the length of what it gives.
  "def",
  "gdef",
  "edef",
  "xdef",
  "let",
  "futurelet",
  "global",
  "long",
  "newcommand",
  "renewcommand",
  "providecommand",
  // Without `trust` KaTeX drops their arguments and throws nothing.
  "href",
  "url",
  "includegraphics",
  "htmlClass",
  "htmlData",
  "htmlId",
  "htmlStyle",
  // Ignores `maxSize`.
  "raisebox",
  // Its text may end with a backslash, which `COMMAND` would take for the start of a command.
  "verb",
]);

const OPTIONS: KatexOptions = {
  output: "mathml",
  trust: false,
  throwOnError: true,
  strict: "ignore",
  maxExpand: 1000,
  maxSize: 20,
};

const isRefused = (tex: string): boolean =>
  Array.from(tex.matchAll(COMMAND), ([, name = ""]) => name).some((name) =>
    REFUSED_COMMANDS.has(name),
  );

export const renderFormula: FormulaRenderer = (tex, isDisplay) => {
  if (tex.length > MAX_FORMULA_LENGTH || isRefused(tex)) {
    return undefined;
  }
  try {
    return adaptMathml(katex.renderToString(tex, { ...OPTIONS, displayMode: isDisplay }));
  } catch {
    // The reader sees the source, which shows the mistake.
    return undefined;
  }
};
