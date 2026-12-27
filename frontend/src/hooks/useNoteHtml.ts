import { queryOptions, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { findNeeds } from "../utils/noteNeeds";
import { parseMarkdown } from "../utils/parseMarkdown";

// The browser keeps a loaded module, so there is nothing to refresh.
const MODULE = { staleTime: Infinity, gcTime: Infinity, networkMode: "always" } as const;

const formulaModule = queryOptions({
  ...MODULE,
  queryKey: ["note-renderer", "formula"],
  queryFn: async () => (await import("../utils/renderFormula")).renderFormula,
});
const highlightModule = queryOptions({
  ...MODULE,
  queryKey: ["note-renderer", "highlight"],
  queryFn: async () => (await import("../utils/highlightCode")).highlightCode,
});

export interface NoteHtmlOptions {
  /** Keep the array between the renders: the note is parsed again for a new one. */
  matchedWords?: readonly string[];
}

/** The HTML of a note: the source of its code and formulas until their libraries are loaded. */
export function useNoteHtml(content: string, { matchedWords }: NoteHtmlOptions): string {
  const words = useMemo(() => (matchedWords ? { matchedWords } : {}), [matchedWords]);
  const plain = useMemo(() => parseMarkdown(content, words), [content, words]);
  const needs = useMemo(() => findNeeds(plain), [plain]);
  const formulaQ = useQuery({ ...formulaModule, enabled: needs.formula });
  const highlightQ = useQuery({ ...highlightModule, enabled: needs.highlight });

  // A query that is not enabled still gives what another note has loaded.
  const formula = needs.formula ? formulaQ.data : undefined;
  const highlight = needs.highlight ? highlightQ.data : undefined;

  return useMemo(() => {
    if (!formula && !highlight) {
      return plain;
    }
    return parseMarkdown(content, {
      ...words,
      ...(formula ? { formula } : {}),
      ...(highlight ? { highlight } : {}),
    });
  }, [content, plain, formula, highlight, words]);
}
