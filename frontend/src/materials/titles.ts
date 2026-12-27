/** The titles of materials by their id. */
export type TitlesById = Readonly<Record<string, string>>;

export interface MaterialTitles {
  byId: TitlesById;
  /** The ids in the order of the titles. */
  ids: readonly string[];
}

const collator = new Intl.Collator();

export function sortTitles(byId: TitlesById): MaterialTitles {
  const ids = Object.entries(byId)
    .sort(([, a], [, b]) => collator.compare(a, b))
    .map(([id]) => id);
  return { byId, ids };
}
