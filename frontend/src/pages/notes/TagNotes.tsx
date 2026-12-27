import { errorMessage } from "../../api/client";
import { NoteStrip, noteLabel, type NotePick } from "../../components/NoteStrip";
import { useNotesMeta, usePossibleLinks } from "../../notes/queries";

interface TagNotesProps {
  noteId: string;
  noteTags: string[];
  pick?: NotePick;
}

/** The notes sharing tags with the note, each with the tags it shares. */
export function TagNotes({ noteId, noteTags, pick }: TagNotesProps) {
  const possibleQ = usePossibleLinks(noteId);
  const metaQ = useNotesMeta();

  if (possibleQ.error) {
    return (
      <p className="error" role="alert">
        Notes sharing tags error: {errorMessage(possibleQ.error)}
      </p>
    );
  }

  const notes = possibleQ.data?.items ?? [];
  if (notes.length === 0) {
    return null;
  }
  const titles = metaQ.data?.titles.byId ?? {};
  const ownTags = new Set(noteTags);

  return (
    <NoteStrip
      pick={pick}
      heading="Notes sharing tags"
      items={notes.map((note) => ({
        noteId: note.note_id,
        label: noteLabel({ title: note.title, materialId: note.material_id }, titles),
        content: note.content,
        extra: (
          <ul className="note-strip__tags" aria-label="Shared tags">
            {note.tags
              .filter((tag) => ownTags.has(tag))
              .map((tag) => (
                <li key={tag}>#{tag}</li>
              ))}
          </ul>
        ),
      }))}
    />
  );
}
