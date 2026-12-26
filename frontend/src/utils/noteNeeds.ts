import { findCodeLanguage } from "./codeLanguages";

const FORMULA = /<(?:span|div) class="formula/;
const CODE_BLOCK = /<code class="language-([^"]*)"/g;

export interface NoteNeeds {
  formula: boolean;
  highlight: boolean;
}

/**
 * The libraries a note needs, by its HTML from `parseMarkdown`. A text cannot fake them: `<` is
 * escaped in it.
 */
export function findNeeds(html: string): NoteNeeds {
  return {
    formula: FORMULA.test(html),
    highlight: Array.from(html.matchAll(CODE_BLOCK), ([, name]) => findCodeLanguage(name)).some(
      Boolean,
    ),
  };
}
