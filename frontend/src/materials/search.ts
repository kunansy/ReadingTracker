import type { MaterialTypesEnum } from "../api/schema";
import { isMaterialType } from "../types";

export const MATERIAL_SEARCH_DEBOUNCE_MS = 300;
// The same limit as MAX_SEARCH_TEXT_LENGTH of the API.
export const MATERIAL_SEARCH_MAX_LENGTH = 100;

export type MaterialSearch = {
  material_type: string;
  tags_query: string[];
  title_query: string;
  author: string;
};

export type MaterialFilters = {
  material_type?: MaterialTypesEnum;
  tags_query?: string;
  title_query?: string;
  author?: string;
};

type OutlinedParam = "true" | "false" | "";

export type CompletedSearch = MaterialSearch & { is_outlined: OutlinedParam };

export type CompletedFilters = MaterialFilters & { is_outlined?: boolean };

export function readMaterialSearch(params: URLSearchParams): MaterialSearch {
  const tags = params.get("tags_query");
  return {
    material_type: params.get("material_type") ?? "",
    tags_query: tags ? tags.split(" ") : [],
    title_query: params.get("title_query") ?? "",
    author: params.get("author") ?? "",
  };
}

export function toMaterialFilters(search: MaterialSearch): MaterialFilters {
  const titleQuery = search.title_query.trim();
  const author = search.author.trim();
  return {
    ...(isMaterialType(search.material_type) ? { material_type: search.material_type } : {}),
    ...(search.tags_query.length ? { tags_query: search.tags_query.join(" ") } : {}),
    ...(titleQuery ? { title_query: titleQuery } : {}),
    ...(author ? { author } : {}),
  };
}

function readOutlinedParam(value: string | null): OutlinedParam {
  return value === "true" || value === "false" ? value : "";
}

export function readCompletedSearch(params: URLSearchParams): CompletedSearch {
  return {
    ...readMaterialSearch(params),
    is_outlined: readOutlinedParam(params.get("is_outlined")),
  };
}

export function toCompletedFilters(search: CompletedSearch): CompletedFilters {
  return {
    ...toMaterialFilters(search),
    ...(search.is_outlined ? { is_outlined: search.is_outlined === "true" } : {}),
  };
}

/** Whether the repeat queue is limited to the outlined materials. */
export function readOnlyOutlined(params: URLSearchParams): boolean {
  const value = params.get("only_outlined");
  return value === "on" || value === "true";
}

/** The filters as URL parameters: an empty filter is left out. */
export function writeMaterialSearch(search: MaterialSearch): Record<string, string> {
  const filters = toMaterialFilters(search);
  const params: Record<string, string> = {};

  if (filters.title_query) params.title_query = filters.title_query;
  if (filters.author) params.author = filters.author;
  if (filters.material_type) params.material_type = filters.material_type;
  if (filters.tags_query) params.tags_query = filters.tags_query;

  return params;
}

export function hasMaterialFilters(filters: MaterialFilters): boolean {
  return Object.values(filters).some(Boolean);
}
