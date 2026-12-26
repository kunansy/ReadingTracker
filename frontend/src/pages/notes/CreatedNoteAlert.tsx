import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";

interface CreatedNoteAlertProps {
  noteId: string;
  onAddLink: (noteId: string) => void;
}

/** A new tab keeps the form, which may already hold the next note. */
function openInNewTab(path: string): void {
  window.open(path, "_blank", "noopener");
}

export function CreatedNoteAlert({ noteId, onAddLink }: CreatedNoteAlertProps) {
  const { triggers } = useContextMenu();
  const menuItems = (): MenuItem[] => [
    {
      label: "Open",
      action: () => {
        openInNewTab(`/notes/${noteId}`);
      },
    },
    {
      label: "Edit",
      action: () => {
        openInNewTab(`/notes/${noteId}/update`);
      },
    },
    {
      label: "Add link",
      action: () => {
        onAddLink(noteId);
      },
    },
  ];

  return (
    <div className="alert success hover add-note-alert" {...triggers(menuItems)}>
      {`Note '${noteId}' created`}
      <ActionsButton getItems={menuItems} />
    </div>
  );
}
