import { keepPreviousData, skipToken, useQuery } from "@tanstack/react-query";

import { useDebounce } from "../lib/debounce";
import type { SpellError } from "../types";

const SPELLER_URL = "https://speller.yandex.net/services/spellservice.json/checkText";
const DEBOUNCE_MS = 750;
const REGEXP_SPECIAL = /[.*+?^${}()|[\]\\]/g;

/** Matches `word` only where it is not a part of a longer word, in any alphabet. */
function wholeWord(word: string): RegExp {
  const escaped = word.replace(REGEXP_SPECIAL, "\\$&");
  return new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, "gu");
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

/** The speller answers with a list of `{ word, s: suggestions }`; anything else reads as no errors. */
function parseErrata(body: unknown): SpellError[] {
  if (!Array.isArray(body)) {
    return [];
  }
  return body.flatMap((item: unknown) => {
    if (item === null || typeof item !== "object" || !("word" in item)) {
      return [];
    }
    if (typeof item.word !== "string") {
      return [];
    }
    const suggestions = "s" in item && isStringArray(item.s) ? item.s : [];
    return [{ word: item.word, suggestions }];
  });
}

async function checkSpelling(text: string, signal: AbortSignal): Promise<SpellError[]> {
  const resp = await fetch(`${SPELLER_URL}?text=${encodeURIComponent(text)}`, { signal });
  if (!resp.ok) {
    throw new Error(`Spell checker failed: ${resp.status}`);
  }
  return parseErrata(await resp.json());
}

export function useSpellChecker(
  content: string,
  setContent: (content: string) => void,
  isEnabled: boolean,
) {
  const text = isEnabled && content.trim() ? content : "";
  // Starts from nothing, so that the text a page opens with waits for its turn too.
  const settledText = useDebounce(text, DEBOUNCE_MS, "");

  const checkQ = useQuery({
    queryKey: ["spell-check", settledText],
    queryFn: settledText ? ({ signal }) => checkSpelling(settledText, signal) : skipToken,
    // The errors stay on the screen while the corrected text is being checked.
    ...(settledText ? { placeholderData: keepPreviousData } : {}),
    staleTime: Infinity,
    retry: false,
  });

  // A word that has been replaced is gone before the next check says so.
  const found = text ? (checkQ.data ?? []) : [];
  const spellErrors = found.filter((error) => wholeWord(error.word).test(content));

  const replaceWord = (error: SpellError, suggestion: string) => {
    setContent(content.replace(wholeWord(error.word), () => suggestion));
  };

  return { spellErrors, replaceWord };
}
