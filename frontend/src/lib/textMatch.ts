export type TextRange = { start: number; end: number };

// Measured on single words: a typo together with another ending ("памать", "памяти") gives 0.27.
const WORD_SIMILARITY_THRESHOLD = 0.25;
const TRIGRAM_LENGTH = 3;

function findOccurrences(lowered: string, query: string): TextRange[] {
  const ranges: TextRange[] = [];
  if (!query) {
    return ranges;
  }
  let start = lowered.indexOf(query);
  while (start !== -1) {
    const end = start + query.length;
    ranges.push({ start, end });
    start = lowered.indexOf(query, end);
  }
  return ranges;
}

function mergeRanges(ranges: readonly TextRange[]): TextRange[] {
  const sorted = [...ranges].sort((a, b) => a.start - b.start);
  return sorted.reduce<TextRange[]>((merged, range) => {
    const last = merged.at(-1);
    if (!last || range.start > last.end) {
      return [...merged, range];
    }
    return [...merged.slice(0, -1), { start: last.start, end: Math.max(last.end, range.end) }];
  }, []);
}

/** Every occurrence of the queries in any case, in the order of the text and without overlaps. */
export function findSubstrings(text: string, queries: readonly string[]): TextRange[] {
  const lowered = text.toLowerCase();
  // Lowering the case may change the length ("İ"), and then the indexes do not fit the text.
  if (lowered.length !== text.length) {
    return [];
  }
  return mergeRanges(queries.flatMap((query) => findOccurrences(lowered, query.toLowerCase())));
}

function splitWords(text: string): (TextRange & { word: string })[] {
  return [...text.matchAll(/[\p{L}\p{N}]+/gu)].map((match) => ({
    word: match[0],
    start: match.index,
    end: match.index + match[0].length,
  }));
}

/** The trigrams of pg_trgm: a word is padded with two spaces before it and one after. */
function trigrams(text: string): Set<string> {
  return new Set(
    splitWords(text.toLowerCase()).flatMap(({ word }) => {
      const padded = `  ${word} `;
      return Array.from({ length: padded.length - TRIGRAM_LENGTH + 1 }, (_, i) =>
        padded.slice(i, i + TRIGRAM_LENGTH),
      );
    }),
  );
}

function similarity(a: ReadonlySet<string>, b: ReadonlySet<string>): number {
  const common = [...a].filter((trigram) => b.has(trigram)).length;
  const total = a.size + b.size - common;
  return total === 0 ? 0 : common / total;
}

function findMostSimilar(text: string, query: string): TextRange[] {
  const queryTrigrams = trigrams(query);
  const words = splitWords(text).map(({ word, start, end }) => ({
    range: { start, end },
    score: similarity(queryTrigrams, trigrams(word)),
  }));
  const best = Math.max(0, ...words.map(({ score }) => score));
  if (best < WORD_SIMILARITY_THRESHOLD) {
    return [];
  }
  return words.filter(({ score }) => score === best).map(({ range }) => range);
}

/** For every word of the query its occurrences, or else the words of the text most like it. */
export function findSimilarWords(text: string, query: string): TextRange[] {
  const ranges = query
    .split(/\s+/)
    .filter(Boolean)
    .flatMap((word) => {
      const exact = findSubstrings(text, [word]);
      return exact.length > 0 ? exact : findMostSimilar(text, word);
    });
  return mergeRanges(ranges);
}
