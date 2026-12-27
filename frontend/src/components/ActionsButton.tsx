import type { Ref } from "react";

import { useContextMenu, type MenuItem } from "../contexts/ContextMenuContext";

interface ActionsButtonProps {
  getItems: () => MenuItem[];
  label?: string;
  ref?: Ref<HTMLButtonElement> | undefined;
}

export function ActionsButton({ getItems, label = "Actions", ref }: ActionsButtonProps) {
  const { open } = useContextMenu();

  return (
    <button
      ref={ref}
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
