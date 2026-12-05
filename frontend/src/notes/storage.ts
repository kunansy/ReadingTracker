/** localStorage keys that hold note text; logout clears them. */
export const NOTE_DRAFT_KEY = "add-note-draft";
export const LINK_REF_CACHE_PREFIX = "link-ref-";

export function linkRefCacheKey(linkId: string): string {
  return `${LINK_REF_CACHE_PREFIX}${linkId}`;
}
