import { memo, useRef } from "react";

import { useFormulaTabStops } from "../hooks/useFormulaTabStops";
import { type NoteHtmlOptions, useNoteHtml } from "../hooks/useNoteHtml";

import "../styles/notes/note_content.css";

interface NoteContentProps extends NoteHtmlOptions {
  content: string;
  className?: string;
  /** Nothing in a preview takes the focus or scrolls. */
  isPreview?: boolean;
}

/** The text of a note. Memoized: a render of the page must not parse every note again. */
export const NoteContent = memo(function NoteContent({
  content,
  className = "",
  isPreview,
  ...options
}: NoteContentProps) {
  const ref = useRef<HTMLDivElement>(null);
  const html = useNoteHtml(content, options);
  useFormulaTabStops(ref, html, isPreview);
  return (
    <div
      ref={ref}
      className={`note-content ${className}`.trim()}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
});
