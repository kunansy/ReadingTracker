import type { ReactNode } from "react";

export interface MaterialFact {
  label: string;
  value: ReactNode;
}

interface MaterialFactsProps {
  facts: readonly MaterialFact[];
  /** Names the group when a card has more than one. */
  title?: string;
}

export function MaterialFacts({ facts, title }: MaterialFactsProps) {
  return (
    <div className="material-facts">
      {title ? <h3 className="material-facts__title">{title}</h3> : null}
      <dl className="material-facts__list">
        {facts.map((fact) => (
          <div key={fact.label} className="material-facts__item">
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
