import DOMPurify from "dompurify";
import { Marked, type MarkedExtension } from "marked";

import { findBlockFormula, formulaExtensions, hideFormulas } from "./formula";
import { showUnpairedIndexTags, startsWithIndexTag } from "./indexTags";
import { typeset } from "./typography";

// With `breaks` marked looks for a new line after every space of a run: quadratic on a long one.
const MAX_SPACES = 256;
const LONG_SPACES = new RegExp(` {${MAX_SPACES},}`, "g");

const MARKDOWN: MarkedExtension = {
  breaks: true,
  extensions: formulaExtensions,
  hooks: { emStrongMask: hideFormulas },
  // undefined: not a token, the source stays text; false: the default tokenizer.
  tokenizer: {
    // Code is written in backticks: the backend takes an indented line for text.
    code: () => undefined,
    html: () => undefined,
    // Unlike a paragraph, a heading underlined with === is searched past a block formula.
    lheading: (src) => (findBlockFormula(src) === undefined ? false : undefined),
    tag: (src) => (startsWithIndexTag(src) ? false : undefined),
  },
  // The new line keeps the words apart where only the text of the HTML is used.
  renderer: { br: () => "<br>\n" },
};
const plain = new Marked(MARKDOWN, { hooks: { processAllTokens: showUnpairedIndexTags } });
const typographic = new Marked(MARKDOWN, {
  hooks: { processAllTokens: (tokens) => typeset(showUnpairedIndexTags(tokens)) },
  // The sanitizer drops the <input> marked makes of it.
  renderer: { checkbox: ({ checked }) => (checked ? "☑ " : "☐ ") },
});

const SANITIZE_OPTIONS = {
  USE_PROFILES: { html: true },
  FORBID_TAGS: [
    "style",
    "form",
    "input",
    "button",
    "textarea",
    "select",
    "video",
    "audio",
    "source",
    "picture",
    "object",
  ],
  // style can cover the page or fetch a url(); id and name can shadow elements the app looks up.
  FORBID_ATTR: ["style", "id", "name", "srcset", "background"],
};

const render = (markdown: Marked, src: string): string =>
  DOMPurify.sanitize(
    markdown.parse(src.replace(LONG_SPACES, " ".repeat(MAX_SPACES)), { async: false }),
    SANITIZE_OPTIONS,
  );

/** Renders a note to HTML that is safe to inject: raw HTML in it is shown as text. */
export const parseMarkdown = (src: string): string => render(typographic, src);

/** `parseMarkdown` without the typography: the characters stay as they were typed. */
export const parseMarkdownAsTyped = (src: string): string => render(plain, src);
