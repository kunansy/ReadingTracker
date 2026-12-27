import type { TitleMatch } from "../api/schema";
import { Highlight } from "../components/Highlight";
import { findSimilarWords, findSubstrings } from "../lib/textMatch";
import type { MaterialFilters } from "./search";

/** What a listed material was found by. */
export type MaterialSearchMatch = Pick<MaterialFilters, "title_query" | "author"> & {
  title_match?: TitleMatch | null;
};

type MatchProps = { text: string; match?: MaterialSearchMatch | undefined };

export function MatchedTitle({ text, match }: MatchProps) {
  const query = match?.title_query ?? "";
  const ranges =
    match?.title_match === "similar"
      ? findSimilarWords(text, query)
      : findSubstrings(text, query.split(/\s+/));

  return <Highlight text={text} ranges={ranges} />;
}

/** The API looks for the author as one string, not by words. */
export function MatchedAuthors({ text, match }: MatchProps) {
  return <Highlight text={text} ranges={findSubstrings(text, [match?.author ?? ""])} />;
}

export function SimilarTitlesNotice({ match }: { match: MaterialSearchMatch }) {
  if (match.title_match !== "similar") {
    return null;
  }
  return (
    <p className="page-hint page-hint--lead" role="status">
      No exact matches, showing similar titles
    </p>
  );
}
