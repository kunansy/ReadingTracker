import { useNavigate } from "react-router-dom";

import { errorMessage } from "../../api/client";
import type { GetMaterialResponse, NoteJson } from "../../api/schema";
import { ActionsButton } from "../../components/ActionsButton";
import { NoteLinkRef, NoteTags } from "../../components/NoteRefs";
import { QueryStateFromResult } from "../../components/QueryState";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { useMaterial } from "../../materials/queries";
import { formatDateTime } from "../../utils/formatDate";
import { parseMarkdown } from "../../utils/parseMarkdown";
import { NoteActionError } from "./NoteActionError";
import { useNoteActions } from "./useNoteActions";
import { useNoteMenuItems } from "./useNoteMenuItems";

interface NoteBlockProps {
  note: NoteJson;
  pageName: string;
}

/** The note itself with its menu. Give it the note id as the key: an error belongs to one note. */
export function NoteBlock({ note, pageName }: NoteBlockProps) {
  const navigate = useNavigate();
  const { triggers } = useContextMenu();
  const { deleteNote, restoreNote, error, dismissError } = useNoteActions();
  const noteMenuItems = useNoteMenuItems({ deleteNote, restoreNote });
  const materialQ = useMaterial(note.material_id);

  const menuItems = (): MenuItem[] => [
    ...noteMenuItems(note),
    {
      label: "Open material notes",
      action: () => {
        navigate(`/notes?material_id=${note.material_id}`);
      },
    },
  ];

  return (
    <div
      className={`note ${note.is_deleted ? "deleted" : ""}`}
      id={note.note_id}
      {...triggers(menuItems)}
    >
      <ActionsButton getItems={menuItems} />
      <p className="little-text">Note number: {note.note_number}</p>
      <NoteActionError error={error} dismissError={dismissError} />
      <p className="medium-text hover">Note id: {note.note_id}</p>
      {note.title ? <p className="note-title large-text">«{note.title}»</p> : null}
      <p
        className="note-content"
        dangerouslySetInnerHTML={{ __html: parseMarkdown(note.content) }}
      />
      <NoteTags tags={note.tags} />
      <NoteLinkRef linkId={note.link_id} />
      <p className="medium-text">
        {pageName}: {note.page} of {materialQ.data?.material.pages}
      </p>
      <p className="medium-text">Added at: {formatDateTime(note.added_at)}</p>
      <hr />

      <QueryStateFromResult
        query={materialQ}
        loading={<p className="medium-text">Loading material info…</p>}
        errorRenderer={(err) => <p className="error">Material error: {errorMessage(err)}</p>}
      >
        {(materialResponse: GetMaterialResponse | undefined) => {
          const material = materialResponse?.material;
          if (!material) {
            return <p>Material not found</p>;
          }
          return (
            <>
              <p className="medium-text">Material id: {material.material_id}</p>
              <p className="medium-text">Material title: «{material.title}»</p>
              <p className="medium-text">Material authors: {material.authors}</p>
              <p className="medium-text">Material type: {material.material_type}</p>
              <p className="medium-text">
                Is material outlined: {material.is_outlined ? "Yes" : "No"}
              </p>
            </>
          );
        }}
      </QueryStateFromResult>

      <p className="medium-text" title="How many notes link to this one">
        Links count: {note.links_count}
      </p>

      <div role="status">{note.is_deleted ? <p className="error">Deleted</p> : null}</div>
    </div>
  );
}
