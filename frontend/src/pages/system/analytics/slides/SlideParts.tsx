import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

interface SlideQueryProps<T> {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}

/** The loading and error states every slide shares; data of another period is marked as busy. */
export function SlideQuery<T>({ query, children }: SlideQueryProps<T>) {
  if (query.data !== undefined) {
    return (
      <div className="slide__body" aria-busy={query.isPlaceholderData}>
        {query.isRefetchError ? (
          <p className="slide__stale" role="status">
            Could not refresh, showing earlier data.
          </p>
        ) : null}
        {children(query.data)}
      </div>
    );
  }
  if (query.error) {
    return (
      <p className="error" role="alert">
        Could not load the chart: {query.error.message}
      </p>
    );
  }
  return (
    <p className="slide__loading" role="status">
      Loading the chart…
    </p>
  );
}

/** The one sentence a slide leads with: what was done, or the next step when nothing was. */
export function Takeaway({ children }: { children: ReactNode }) {
  return <p className="slide__takeaway">{children}</p>;
}

export interface Stat {
  label: string;
  value: string;
  note?: string;
}

export function Stats({ items }: { items: readonly Stat[] }) {
  return (
    <dl className="slide__stats">
      {items.map((item) => (
        <div key={item.label} className="stat">
          <dt className="stat__label">{item.label}</dt>
          <dd className="stat__value">
            {item.value}
            {item.note ? <span className="stat__note">{item.note}</span> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}
