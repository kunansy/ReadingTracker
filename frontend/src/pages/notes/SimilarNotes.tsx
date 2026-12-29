import { errorMessage, isNotImplemented } from "../../api/client";
import { NoteStrip, noteLabel, type NotePick } from "../../components/NoteStrip";
import { QueryStateFromResult } from "../../components/QueryState";
import { useNotesMeta, useSimilarNotes } from "../../notes/queries";

/** The notes about the same thing as the note; nothing when the search by meaning is off. */
export function SimilarNotes({ noteId, pick }: { noteId: string; pick?: NotePick }) {
  const similarQ = useSimilarNotes(noteId);
  const metaQ = useNotesMeta();

  const titles = metaQ.data?.titles.byId ?? {};

  return (
    <QueryStateFromResult
      query={similarQ}
      loading={null}
      errorRenderer={(err) =>
        isNotImplemented(err) ? null : (
          <p className="error" role="alert">
            Similar notes error: {errorMessage(err)}
          </p>
        )
      }
    >
      {(data) => {
        if (data.items.length === 0) {
          return null;
        }
        return (
          <NoteStrip
            pick={pick}
            heading="Similar notes"
            items={data.items.map((note) => ({
              noteId: note.note_id,
              label: noteLabel(
                { title: note.title, materialId: note.material_id, chapter: note.chapter },
                titles,
              ),
              content: note.content,
            }))}
          />
        );
      }}
    </QueryStateFromResult>
  );
}
