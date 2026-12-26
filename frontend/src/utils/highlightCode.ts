import hljs from "highlight.js/lib/core";
import cpp from "highlight.js/lib/languages/cpp";
import latex from "highlight.js/lib/languages/latex";
import python from "highlight.js/lib/languages/python";
import rust from "highlight.js/lib/languages/rust";
import type { LanguageFn } from "highlight.js";

import type { CodeLanguage } from "./codeLanguages";
import type { CodeRenderer } from "./parseMarkdown";

/** A longer block would add tens of thousands of elements to the page. */
export const MAX_CODE_LENGTH = 20_000;
/** The grammars backtrack on it: 10,000 digits and a letter take WebKit ten seconds. */
const LONG_WORD = /\w{1000}/;

const GRAMMARS: Record<CodeLanguage, LanguageFn> = { cpp, latex, python, rust };
for (const [name, grammar] of Object.entries(GRAMMARS)) {
  hljs.registerLanguage(name, grammar);
}

/** The code with its tokens in spans, escaped. */
export const highlightCode: CodeRenderer = (code, language) => {
  if (code.length > MAX_CODE_LENGTH || LONG_WORD.test(code)) {
    return undefined;
  }
  return hljs.highlight(code, { language }).value;
};
