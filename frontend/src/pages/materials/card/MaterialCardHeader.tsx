import type { ReactNode } from "react";

interface MaterialCardHeaderProps {
  type: string;
  title: ReactNode;
  authors?: ReactNode;
  /** 1-based position in the whole list, shown as "position / total". */
  position?: { index: number; total: number };
  /** A state worth a word next to the type, e.g. "Outlined". */
  badge?: string;
}

export function MaterialCardHeader({
  type,
  title,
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
      <h2 className="material-card__title">{title}</h2>
      {authors ? <p className="material-card__authors">{authors}</p> : null}
    </div>
  );
}
