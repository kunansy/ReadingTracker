import { memo } from "react";

import { parseMarkdown } from "../utils/parseMarkdown";

interface NoteContentProps {
  content: string;
}

/** The text of a note. Memoized: a render of the page must not parse every note again. */
export const NoteContent = memo(function NoteContent({ content }: NoteContentProps) {
  return (
    <p className="note-content" dangerouslySetInnerHTML={{ __html: parseMarkdown(content) }} />
  );
});
