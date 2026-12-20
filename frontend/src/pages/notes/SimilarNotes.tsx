import { Link } from "react-router-dom";

import { ApiError, errorMessage } from "../../api/client";
import { useNotesMeta, useSimilarNotes } from "../../notes/queries";
import { parseMarkdown } from "../../utils/parseMarkdown";

const SEARCH_BY_MEANING_IS_OFF = 501;

/** The notes about the same thing as the note; nothing when the search by meaning is off. */
export function SimilarNotes({ noteId }: { noteId: string }) {
  const similarQ = useSimilarNotes(noteId);
  const metaQ = useNotesMeta();

  if (similarQ.error) {
    if (similarQ.error instanceof ApiError && similarQ.error.status === SEARCH_BY_MEANING_IS_OFF) {
      return null;
    }
    return (
      <p className="error" role="alert">
        Similar notes error: {errorMessage(similarQ.error)}
      </p>
    );
  }

  const similar = similarQ.data?.items ?? [];
  if (similar.length === 0) {
    return null;
  }
  const titles = metaQ.data?.titles ?? {};

  return (
    <section className="similar-notes" aria-labelledby="similar-notes-heading">
      <h3 className="similar-notes__heading" id="similar-notes-heading">
        Similar notes
      </h3>
      <ol className="similar-notes__list">
        {similar.map((note) => (
          <li key={note.note_id} className="similar-notes__item">
            <Link className="similar-notes__link" to={`/notes/${note.note_id}`}>
              {note.title ? `«${note.title}»` : `«${titles[note.material_id] ?? "Note"}»`}
              {note.chapter ? `, chapter ${note.chapter}` : ""}
            </Link>
            <div
              className="note-content"
              dangerouslySetInnerHTML={{ __html: parseMarkdown(note.content) }}
            />
          </li>
        ))}
      </ol>
    </section>
  );
}
