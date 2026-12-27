import { queryOptions, skipToken, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { GetNotesMetaResponse } from "../api/schema";
import { sortTitles } from "../materials/titles";
import type { ResolvedTheme } from "../theme/themePreference";
import { isUuid } from "../utils/isUuid";

const META_STALE_TIME_MS = 10 * 60 * 1000;

export const noteKeys = {
  all: ["notes"],
  byId: (noteId: string) => ["notes", noteId] as const,
  meta: (materialId: string) => ["notes", "meta", materialId] as const,
  searchAll: ["notes", "search"],
  search: (query: object) => ["notes", "search", query] as const,
  links: (noteId: string, nextToken: string | undefined, order: string) =>
    ["notes", "links", noteId, nextToken, order] as const,
  possibleLinks: (noteId: string) => ["notes", "possible-links", noteId] as const,
  similar: (noteId: string) => ["notes", "similar", noteId] as const,
  tags: (materialId: string) => ["notes", "tags", materialId] as const,
  graph: (materialId: string, theme: ResolvedTheme) =>
    ["notes", "graph", materialId, theme] as const,
  linksNetwork: (noteId: string, theme: ResolvedTheme) =>
    ["notes", "links-network", noteId, theme] as const,
  autocomplete: (query: string) => ["notes", "autocomplete", query] as const,
} as const;

export function isLinksKeyOf(queryKey: readonly unknown[], noteId: string): boolean {
  return queryKey[0] === "notes" && queryKey[1] === "links" && queryKey[2] === noteId;
}

/** Whether the query answers 404 once the note is deleted: its links, graph and similar notes. */
export function needsLiveNote(queryKey: readonly unknown[], noteId: string): boolean {
  return queryKey[0] === "notes" && queryKey[2] === noteId;
}

function withSortedTitles(meta: GetNotesMetaResponse) {
  return { ...meta, titles: sortTitles(meta.titles) };
}

/** An empty `materialId` loads the meta of all materials. */
export function notesMetaOptions(materialId = "") {
  return queryOptions({
    queryKey: noteKeys.meta(materialId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/meta", {
          params: { query: { material_id: materialId || undefined } },
        }),
      ),
    select: withSortedTitles,
    staleTime: META_STALE_TIME_MS,
  });
}

export function useNotesMeta(materialId = "") {
  return useQuery(notesMetaOptions(materialId));
}

export function noteQueryOptions(noteId: string) {
  return queryOptions({
    queryKey: noteKeys.byId(noteId),
    queryFn: noteId
      ? () => unwrap(api.GET("/api/v1/notes/{note_id}", { params: { path: { note_id: noteId } } }))
      : skipToken,
  });
}

export function useNote(noteId: string) {
  return useQuery(noteQueryOptions(noteId));
}

/** An empty `materialId` loads the tags of all materials unless `requireMaterial` is set. */
export function useNoteTags(materialId: string, { requireMaterial = false } = {}) {
  const isSkipped = requireMaterial && !isUuid(materialId);
  return useQuery({
    queryKey: noteKeys.tags(materialId),
    queryFn: isSkipped
      ? skipToken
      : () =>
          unwrap(
            api.GET("/api/v1/notes/tags", {
              params: { query: { material_id: materialId || undefined } },
            }),
          ),
  });
}

const POSSIBLE_LINKS_LIMIT = 20;

/** The notes sharing at least one tag with the note, the most shared tags first. */
export function usePossibleLinks(noteId: string) {
  return useQuery({
    queryKey: noteKeys.possibleLinks(noteId),
    queryFn: isUuid(noteId)
      ? () =>
          unwrap(
            api.GET("/api/v1/notes/possible-links", {
              params: { query: { note_id: noteId, limit: POSSIBLE_LINKS_LIMIT } },
            }),
          )
      : skipToken,
  });
}

const SIMILAR_NOTES_LIMIT = 5;

/** The notes closest to the note by meaning. */
export function useSimilarNotes(noteId: string) {
  return useQuery({
    queryKey: noteKeys.similar(noteId),
    queryFn: isUuid(noteId)
      ? () =>
          unwrap(
            api.GET("/api/v1/notes/similar", {
              params: { query: { note_id: noteId, limit: SIMILAR_NOTES_LIMIT } },
            }),
          )
      : skipToken,
  });
}
