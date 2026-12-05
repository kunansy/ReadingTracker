import { useContextMenu, type MenuItem } from "../contexts/ContextMenuContext";

interface ActionsButtonProps {
  getItems: () => MenuItem[];
  label?: string;
}

export function ActionsButton({ getItems, label = "Actions" }: ActionsButtonProps) {
  const { open } = useContextMenu();

  return (
    <button
      type="button"
      className="actions-button"
      aria-haspopup="menu"
      aria-label={label}
      onClick={(e) => {
        // Otherwise the click reaches the window listener that closes the menu.
        e.stopPropagation();
        const box = e.currentTarget.getBoundingClientRect();
        open(box.left, box.bottom, getItems());
      }}
    >
      ⋯
    </button>
  );
}
