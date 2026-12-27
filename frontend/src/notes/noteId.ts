import { isUuid } from "../utils/isUuid";

/** The note an address names, in its path or in its `note_id`; undefined without a valid id. */
export function noteIdOf(
  noteIdParam: string | undefined,
  searchParams: URLSearchParams,
): string | undefined {
  return [noteIdParam, searchParams.get("note_id")].map((id) => (id ?? "").trim()).find(isUuid);
}
