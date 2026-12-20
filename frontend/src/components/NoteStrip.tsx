import { useId, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { parseMarkdown } from "../utils/parseMarkdown";

interface LabelledNote {
  title: string | null;
  materialId: string;
  chapter?: string;
}

/** «title», else «material title», else «Note»; with the chapter when there is one. */
export function noteLabel(note: LabelledNote, titles: Record<string, string>): string {
  const name = note.title || (titles[note.materialId] ?? "Note");
  const chapter = note.chapter ? `, chapter ${note.chapter}` : "";
  return `«${name}»${chapter}`;
}

export interface NoteStripItem {
  noteId: string;
  label: string;
  content: string;
  extra?: ReactNode;
}

/** Picks a note of the strip, e.g. as the link of a note being edited. */
export interface NotePick {
  selectedId: string;
  onPick: (noteId: string) => void;
}

interface NoteStripProps {
  heading: string;
  items: NoteStripItem[];
  pick?: NotePick;
}

/** A row of note cards scrolled sideways; tabbing through the card links scrolls it. */
export function NoteStrip({ heading, items, pick }: NoteStripProps) {
  const headingId = useId();

  return (
    <section className="note-strip" aria-labelledby={headingId}>
      <h3 className="note-strip__heading" id={headingId}>
        {heading}
      </h3>
      <ol className="note-strip__list" aria-labelledby={headingId}>
        {items.map((item) => (
          <li key={item.noteId} className="note-strip__card">
            <Link
              className="note-strip__link"
              to={`/notes/${item.noteId}`}
              {...(pick ? { target: "_blank", rel: "noopener noreferrer" } : {})}
            >
              {item.label}
            </Link>
            {pick ? (
              <button
                type="button"
                className="hint-button note-strip__pick"
                aria-label={`Link to ${item.label}`}
                aria-pressed={pick.selectedId === item.noteId}
                onClick={() => {
                  pick.onPick(item.noteId);
                }}
              >
                {pick.selectedId === item.noteId ? "Linked" : "Link to this"}
              </button>
            ) : null}
            {item.extra}
            <div
              className="note-content note-strip__content"
              dangerouslySetInnerHTML={{ __html: parseMarkdown(item.content) }}
            />
          </li>
        ))}
      </ol>
    </section>
  );
}
