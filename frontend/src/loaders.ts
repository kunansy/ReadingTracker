import { noop, type QueryClient } from "@tanstack/react-query";
import type { LoaderFunction, Params } from "react-router-dom";

import { sessionOptions } from "./auth/queries";
import { cardListOptions, readCardFilters } from "./cards/queries";
import {
  completedListOptions,
  materialAnalyticsOptions,
  materialOptions,
  materialTagsOptions,
  materialTitlesOptions,
  queueListOptions,
  readingListOptions,
  readingProgressOptions,
  readMaterialTitlesOptions,
  repeatListOptions,
  rereadingListOptions,
} from "./materials/queries";
import {
  readCompletedSearch,
  readMaterialSearch,
  readOnlyOutlined,
  toCompletedFilters,
  toMaterialFilters,
} from "./materials/search";
import { noteIdOf } from "./notes/noteId";
import { noteQueryOptions, notesMetaOptions } from "./notes/queries";
import { notesSearchOptions, readNotesSearch } from "./notes/search";
import { readingLogListOptions, readReadingLogFilters } from "./reading_log/queries";
import { isUuid } from "./utils/isUuid";

interface PageAddress {
  params: Params;
  searchParams: URLSearchParams;
}

/** Sends the requests a page opens with, by its address. */
export type WarmUp = (queryClient: QueryClient, address: PageAddress) => Promise<unknown>[];

const FIRST_PAGE = undefined;

export const warmQueue: WarmUp = (queryClient, { searchParams }) => {
  const filters = toMaterialFilters(readMaterialSearch(searchParams));
  return [queryClient.query(queueListOptions(filters, FIRST_PAGE, "desc"))];
};

export const warmReading: WarmUp = (queryClient) => [
  queryClient.query(readingListOptions(FIRST_PAGE, "desc")),
  queryClient.query(readingProgressOptions()),
];

export const warmCompleted: WarmUp = (queryClient, { searchParams }) => {
  const filters = toCompletedFilters(readCompletedSearch(searchParams));
  return [queryClient.query(completedListOptions(filters, FIRST_PAGE, "desc"))];
};

export const warmCompletedMaterial: WarmUp = (queryClient, { params }) => {
  const { materialId = "" } = params;
  if (!isUuid(materialId)) {
    return [];
  }
  return [
    queryClient.query(materialOptions(materialId)),
    queryClient.query(materialAnalyticsOptions(materialId)),
  ];
};

export const warmRepeat: WarmUp = (queryClient, { searchParams }) => [
  queryClient.query(repeatListOptions(readOnlyOutlined(searchParams), FIRST_PAGE, "asc")),
];

export const warmRereading: WarmUp = (queryClient) => [
  queryClient.query(rereadingListOptions(FIRST_PAGE, "desc")),
];

export const warmMaterialUpdate: WarmUp = (queryClient, { searchParams }) => {
  const materialId = searchParams.get("material_id");
  if (!materialId) {
    return [];
  }
  return [queryClient.query(materialOptions(materialId)), queryClient.query(materialTagsOptions())];
};

export const warmNotesSearch: WarmUp = (queryClient, { searchParams }) => {
  const search = readNotesSearch(searchParams);
  return [
    queryClient.query(notesMetaOptions(search.materialId)),
    queryClient.query(notesSearchOptions(search, FIRST_PAGE, "asc")),
  ];
};

export const warmNote: WarmUp = (queryClient, { params, searchParams }) => {
  const noteId = noteIdOf(params.noteId, searchParams);
  if (!noteId) {
    return [];
  }
  return [queryClient.query(noteQueryOptions(noteId))];
};

export const warmNoteUpdate: WarmUp = (queryClient, address) => {
  const requests = warmNote(queryClient, address);
  if (requests.length === 0) {
    return [];
  }
  return [...requests, queryClient.query(materialTitlesOptions())];
};

export const warmReadingLogs: WarmUp = (queryClient, { searchParams }) => [
  queryClient.query(readingLogListOptions(readReadingLogFilters(searchParams), FIRST_PAGE, "desc")),
  queryClient.query(readMaterialTitlesOptions()),
];

export const warmCards: WarmUp = (queryClient, { searchParams }) => [
  queryClient.query(cardListOptions(readCardFilters(searchParams), FIRST_PAGE, "desc")),
];

async function warmForUser(
  queryClient: QueryClient,
  warmUp: WarmUp,
  address: PageAddress,
): Promise<void> {
  const session = await queryClient.query(sessionOptions());
  if (session !== null) {
    await Promise.all(warmUp(queryClient, address));
  }
}

/**
 * Fills the query cache while the code of the page is loading. The navigation waits for nothing
 * here, and a failure is dropped: the page reads the same queries and shows their state itself.
 */
export function warmLoader(queryClient: QueryClient, warmUp: WarmUp): LoaderFunction {
  return ({ params, url }) => {
    warmForUser(queryClient, warmUp, { params, searchParams: url.searchParams }).catch(noop);
    return null;
  };
}
