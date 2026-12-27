import type { ReactNode } from "react";

interface MaterialCardHeaderProps {
  type: string;
  title: ReactNode;
  /** Lets a control of the card be described by the title. */
  titleId?: string;
  authors?: ReactNode;
  /** 1-based position in the whole list, shown as "position / total". */
  position?: { index: number; total: number } | undefined;
  /** A state worth a word next to the type, e.g. "Outlined". */
  badge?: string | undefined;
}

export function MaterialCardHeader({
  type,
  title,
  titleId,
  authors,
  position,
  badge,
}: MaterialCardHeaderProps) {
  return (
    <div className="material-card__header">
      <p className="material-card__eyebrow">
        <span>{type}</span>
        {position ? (
          <span className="material-card__position">
            {position.index} / {position.total}
          </span>
        ) : null}
        {badge ? <span className="material-card__badge">{badge}</span> : null}
      </p>
      <h2 id={titleId} className="material-card__title">
        {title}
      </h2>
      {authors ? <p className="material-card__authors">{authors}</p> : null}
    </div>
  );
}
