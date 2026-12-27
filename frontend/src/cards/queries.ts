import { queryOptions } from "@tanstack/react-query";

import { api, PAGE_SIZE, unwrap } from "../api/client";
import type { Order } from "../api/schema";

export const cardKeys = {
  all: ["cards"],
  list: (query: object) => ["cards", "list", query] as const,
  notesWithCards: (materialId: string) => ["cards", "notes-with-cards", materialId] as const,
} as const;

export interface CardFilters {
  materialId: string;
  noteId: string;
}

export function readCardFilters(params: URLSearchParams): CardFilters {
  return {
    materialId: params.get("material_id") ?? "",
    noteId: params.get("note_id") ?? "",
  };
}

export function cardListOptions(
  { materialId, noteId }: CardFilters,
  nextToken: string | undefined,
  order: Order,
) {
  return queryOptions({
    queryKey: cardKeys.list({ materialId, noteId, nextToken, order }),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/cards/", {
          params: {
            query: {
              material_id: materialId || undefined,
              note_id: noteId || undefined,
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order,
            },
          },
        }),
      ),
  });
}
