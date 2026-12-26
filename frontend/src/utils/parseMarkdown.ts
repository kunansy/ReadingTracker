import DOMPurify from "dompurify";
import { Marked, type MarkedExtension } from "marked";

import { type CodeLanguage, findCodeLanguage } from "./codeLanguages";
import {
  createFormulaExtensions,
  findBlockFormula,
  type FormulaOptions,
  hideFormulas,
  moveMarksOut,
} from "./formula";
import { typeset } from "./typography";

// With `breaks` marked looks for a new line after every space of a run: quadratic on a long one.
const MAX_SPACES = 256;
const LONG_SPACES = new RegExp(` {${MAX_SPACES},}`, "g");

const MARKDOWN: MarkedExtension = {
  breaks: true,
  hooks: { emStrongMask: hideFormulas },
  // undefined: not a token, the source stays text; false: the default tokenizer.
  tokenizer: {
    // Code is written in backticks: the backend takes an indented line for text.
    code: () => undefined,
    html: () => undefined,
    // Unlike a paragraph, a heading underlined with === is searched past a block formula.
    lheading: (src) => (findBlockFormula(src) === undefined ? false : undefined),
    tag: () => undefined,
  },
  // The new line keeps the words apart where only the text of the HTML is used.
  renderer: { br: () => "<br>\n" },
};
const TYPOGRAPHY: MarkedExtension = {
  hooks: { processAllTokens: typeset },
  // The sanitizer drops the <input> marked makes of it.
  renderer: { checkbox: ({ checked }) => (checked ? "☑ " : "☐ ") },
};

// What KaTeX writes, without the elements and the attributes that load, link or style.
const MATHML_TAGS = [
  "math",
  "menclose",
  "mfrac",
  "mi",
  "mn",
  "mo",
  "mover",
  "mpadded",
  "mphantom",
  "mroot",
  "mrow",
  "mspace",
  "msqrt",
  "mstyle",
  "msub",
  "msubsup",
  "msup",
  "mtable",
  "mtd",
  "mtext",
  "mtr",
  "munder",
  "munderover",
];
// Not `accent`: Chromium draws the bar of \overline through the letters under it.
const MATHML_ATTRIBUTES = [
  "accentunder",
  "columnalign",
  "columnlines",
  "columnspacing",
  "depth",
  "display",
  "displaystyle",
  "fence",
  "height",
  "largeop",
  "linethickness",
  "lspace",
  "mathbackground",
  "mathcolor",
  "mathsize",
  "mathvariant",
  "maxsize",
  "minsize",
  "notation",
  "rowlines",
  "rowspacing",
  "rspace",
  "scriptlevel",
  "separator",
  "stretchy",
  "symmetric",
  "voffset",
  "width",
];

const SANITIZE_OPTIONS = {
  USE_PROFILES: { html: true },
  ADD_TAGS: MATHML_TAGS,
  ADD_ATTR: MATHML_ATTRIBUTES,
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

/** The HTML of the code; undefined when it stays plain. */
export type CodeRenderer = (code: string, language: CodeLanguage) => string | undefined;

/** The libraries come as arguments: they are loaded only for a note that needs them. */
export interface MarkdownOptions extends FormulaOptions {
  highlight?: CodeRenderer;
}

const ENDING_NEWLINE = /\n$/;

const highlightWith = (highlight: CodeRenderer): MarkedExtension => ({
  renderer: {
    code({ text, lang }) {
      const language = findCodeLanguage(lang);
      const html = language && highlight(text.replace(ENDING_NEWLINE, ""), language);
      // false: the default renderer.
      return html === undefined
        ? false
        : `<pre><code class="language-${language}">${html}\n</code></pre>\n`;
    },
  },
});

function render(src: string, options: MarkdownOptions, ...extensions: MarkedExtension[]): string {
  const formulas = { extensions: createFormulaExtensions(options) };
  const markdown = new Marked(MARKDOWN, formulas, ...extensions);
  if (options.highlight) {
    markdown.use(highlightWith(options.highlight));
  }
  const source = options.hasSearchMarks ? moveMarksOut(src) : src;
  return DOMPurify.sanitize(
    markdown.parse(source.replace(LONG_SPACES, " ".repeat(MAX_SPACES)), { async: false }),
    SANITIZE_OPTIONS,
  );
}

/**
 * Renders a note to HTML that is safe to inject: raw HTML in it is shown as text. Without the
 * libraries in `options` the code is plain and a formula is its source.
 */
export const parseMarkdown = (src: string, options: MarkdownOptions = {}): string =>
  render(src, options, TYPOGRAPHY);

/** `parseMarkdown` without the typography: the characters stay as they were typed. */
export const parseMarkdownAsTyped = (src: string): string => render(src, { hasSearchMarks: true });

/** The sources of the formulas a note shows, those in code left out. */
export function listFormulas(src: string): string[] {
  const markdown = new Marked(MARKDOWN, { extensions: createFormulaExtensions() });
  const formulas: string[] = [];
  void markdown.walkTokens(markdown.lexer(src), (token) => {
    if (token.type === "blockFormula" || token.type === "inlineFormula") {
      formulas.push(String(token.text));
    }
  });
  return formulas;
}
