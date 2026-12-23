import type { ReactNode } from "react";

interface MaterialCardFooterProps {
  /** Sits at the start of the row; the action takes the end. */
  toggle?: ReactNode;
  children?: ReactNode;
}

export function MaterialCardFooter({ toggle, children }: MaterialCardFooterProps) {
  return (
    <div className="material-card__footer">
      {toggle}
      {children ? <div className="material-card__action">{children}</div> : null}
    </div>
  );
}
