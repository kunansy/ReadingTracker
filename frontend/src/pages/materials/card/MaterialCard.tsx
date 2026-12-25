import type { ReactNode, Ref } from "react";

import { ActionsButton } from "../../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../../contexts/ContextMenuContext";
import { staggerStyle } from "../../../motion/stagger";

interface MaterialCardProps {
  materialId: string;
  /** The class of the list the card belongs to, e.g. "reading". */
  className?: string;
  /** 0-based position on the page; staggers the entrance. */
  staggerIndex: number;
  getMenuItems: () => MenuItem[];
  actionsButtonRef?: Ref<HTMLButtonElement>;
  children: ReactNode;
}

/** The frame of a material in a list: the context menu and the entrance are the same everywhere. */
export function MaterialCard({
  materialId,
  className = "",
  staggerIndex,
  getMenuItems,
  actionsButtonRef,
  children,
}: MaterialCardProps) {
  const { triggers } = useContextMenu();
  return (
    <div
      id={materialId}
      className={`material material-card hover motion-rise-in ${className}`.trimEnd()}
      style={staggerStyle(staggerIndex)}
      {...triggers(getMenuItems)}
    >
      <ActionsButton ref={actionsButtonRef} getItems={getMenuItems} />
      {children}
    </div>
  );
}

export function materialTitleId(materialId: string): string {
  return `${materialId}-title`;
}
