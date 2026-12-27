import { queryOptions } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import { type Order, type SearchMode, searchModeValues } from "../api/schema";
import { noteKeys } from "./queries";

export const SEARCH_PAGE_SIZE = 10;
// A ranking has no next page: its one page is longer.
const RANKED_PAGE_SIZE = 20;
export const FULLTEXT_MODE: SearchMode = "fulltext";

export interface NotesSearch {
  materialId: string;
  /** An empty chapter is one too: the notes without a chapter. */
  chapter: string | null;
  query: string;
  tagsQuery: string;
  mode: SearchMode;
}

export function parseSearchMode(value: string | null): SearchMode {
  return searchModeValues.find((mode) => mode === value) ?? FULLTEXT_MODE;
}

export function readNotesSearch(params: URLSearchParams): NotesSearch {
  const materialId = params.get("material_id") ?? "";
  const query = params.get("query") ?? "";
  return {
    materialId,
    chapter: materialId ? params.get("chapter") : null,
    query,
    tagsQuery: params.get("tags_query") ?? "",
    // Without a query there is nothing to rank by: the notes are listed.
    mode: query ? parseSearchMode(params.get("mode")) : FULLTEXT_MODE,
  };
}

/** A ranking takes no cursor and no order. */
export function notesSearchOptions(
  { materialId, chapter, query, tagsQuery, mode }: NotesSearch,
  cursor: string | undefined,
  listOrder: Order,
) {
  const isRanked = mode !== FULLTEXT_MODE;
  const nextToken = isRanked ? undefined : cursor;
  const order = isRanked ? undefined : listOrder;
  const rankedMode = isRanked ? mode : undefined;
  const pageSize = isRanked ? RANKED_PAGE_SIZE : SEARCH_PAGE_SIZE;
  return queryOptions({
    queryKey: noteKeys.search({
      materialId,
      chapter,
      query,
      tagsQuery,
      rankedMode,
      pageSize,
      nextToken,
      order,
    }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/search", {
          params: {
            query: {
              material_id: materialId || null,
              chapter,
              query: query || null,
              tags_query: tagsQuery || null,
              ...(rankedMode ? { mode: rankedMode } : {}),
              next_token: nextToken ?? null,
              page_size: pageSize,
              order: order ?? null,
            },
          },
        }),
      ),
  });
}
