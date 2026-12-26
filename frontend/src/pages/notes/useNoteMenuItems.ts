import { useCallback } from "react";
import { useNavigate } from "react-router-dom";

import type { MenuItem } from "../../contexts/ContextMenuContext";
import type { NoteActions } from "./useNoteActions";

interface NoteMenuTarget {
  note_id: string;
  material_id: string;
  cards_count: number;
  /** The search returns no deleted notes and leaves it out. */
  is_deleted?: boolean;
}

/** The menu items a note has wherever it is shown. A deleted note accepts no edits and no cards. */
export function useNoteMenuItems({
  deleteNote,
  restoreNote,
}: Pick<NoteActions, "deleteNote" | "restoreNote">): (note: NoteMenuTarget) => MenuItem[] {
  const navigate = useNavigate();

  return useCallback(
    (note: NoteMenuTarget): MenuItem[] => {
      const openCards: MenuItem[] =
        note.cards_count > 0
          ? [
              {
                label: `Open cards (${note.cards_count})`,
                action: () => {
                  navigate(`/cards/?note_id=${note.note_id}`);
                },
              },
            ]
          : [];

      if (note.is_deleted) {
        return [
          {
            label: "Restore",
            action: () => {
              restoreNote(note.note_id);
            },
          },
          ...openCards,
        ];
      }
      return [
        {
          label: "Edit",
          action: () => {
            navigate(`/notes/${note.note_id}/update`);
          },
        },
        {
          label: "Delete",
          action: () => {
            deleteNote(note.note_id);
          },
        },
        {
          label: "Add card",
          action: () => {
            navigate(`/cards/add?note_id=${note.note_id}&material_id=${note.material_id}`);
          },
        },
        ...openCards,
      ];
    },
    [deleteNote, navigate, restoreNote],
  );
}
