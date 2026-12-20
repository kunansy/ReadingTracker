import { errorMessage, isNotImplemented } from "../../api/client";
import { NoteStrip, type NotePick } from "../../components/NoteStrip";
import { useNotesMeta, useSimilarNotes } from "../../notes/queries";

/** The notes about the same thing as the note; nothing when the search by meaning is off. */
export function SimilarNotes({ noteId, pick }: { noteId: string; pick?: NotePick }) {
  const similarQ = useSimilarNotes(noteId);
  const metaQ = useNotesMeta();

  if (similarQ.error) {
    if (isNotImplemented(similarQ.error)) {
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
    <NoteStrip
      pick={pick}
      heading="Similar notes"
      items={similar.map((note) => ({
        noteId: note.note_id,
        label:
          (note.title ? `«${note.title}»` : `«${titles[note.material_id] ?? "Note"}»`) +
          (note.chapter ? `, chapter ${note.chapter}` : ""),
        content: note.content,
      }))}
    />
  );
}
