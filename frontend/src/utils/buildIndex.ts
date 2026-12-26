import { listFormulas } from "./parseMarkdown";

export type IndexSign = "^" | "_";

/** The text with the index in it and the selection inside its braces. */
interface BuiltIndex {
  value: string;
  start: number;
  end: number;
}

const WORD = /[\p{L}\p{M}\p{N}]/u;
const BREAKS_FORMULA = /[\n`$]/;
/** Stands for the caret; a character for private use, so no note holds it. */
const CARET = "\uE000";

/** The source of the formula the caret is in, by the rules the reader sees the note by. */
function findFormulaAt(value: string, at: number): string | undefined {
  const marked = value.slice(0, at) + CARET + value.slice(at);
  const formula = listFormulas(marked).find((source) => source.includes(CARET));
  return formula?.replace(CARET, "");
}

function findWord(value: string, start: number, end: number): { start: number; end: number } {
  let wordStart = start;
  let wordEnd = end;
  while (WORD.test(value.charAt(wordStart - 1))) {
    wordStart -= 1;
  }
  while (WORD.test(value.charAt(wordEnd))) {
    wordEnd += 1;
  }
  return { start: wordStart, end: wordEnd };
}

/**
 * Makes the selection an index of the word before it. The whole word goes into the formula: a
 * dollar before a digit does not close one. Undefined where no formula would come out.
 */
export function buildIndex(
  value: string,
  start: number,
  end: number,
  sign: IndexSign,
): BuiltIndex | undefined {
  const selected = value.slice(start, end);
  const isInDelimiter = start === end && value.slice(start - 1, start + 1) === "$$";
  if (BREAKS_FORMULA.test(selected) || isInDelimiter) {
    return undefined;
  }
  const opener = `${sign}{`;
  const index = `${opener}${selected}}`;

  if (findFormulaAt(value, start) !== undefined) {
    const from = start + opener.length;
    return {
      value: value.slice(0, start) + index + value.slice(end),
      start: from,
      end: from + selected.length,
    };
  }

  const word = findWord(value, start, end);
  const formula = `$${value.slice(word.start, start)}${index}${value.slice(end, word.end)}$`;
  const next = value.slice(0, word.start) + formula + value.slice(word.end);
  const from = start + 1 + opener.length;
  if (findFormulaAt(next, from) !== formula) {
    return undefined;
  }
  return { value: next, start: from, end: from + selected.length };
}
