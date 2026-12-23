import { useState } from "react";

import { errorMessage } from "../../api/client";
import type { MaterialStatistics } from "../../api/schema";
import { itemsLabelLower } from "../../materials/format";
import { useMaterialAnalytics } from "../../materials/queries";
import { outlineNudge } from "../../motivation/pageHints";

function Statistics({ statistics: ms }: { statistics: MaterialStatistics }) {
  const ill = itemsLabelLower(ms.material.material_type);
  const isCompleted = ms.completed_at != null;
  const nudge = isCompleted ? outlineNudge(ms.notes_count, ms.material.is_outlined) : null;
  return (
    <>
      <p>
        {" "}
        {isCompleted ? "Was" : "Is"} being reading: {ms.duration} days{" "}
      </p>
      <p> Total duration: {ms.total_reading_duration} </p>
      <p>
        {" "}
        Total {ill} completed: {ms.total}, {ms.percent_completed}%{" "}
      </p>
      <p> Notes count: {ms.notes_count} notes </p>
      <p>
        {" "}
        Mean: {ms.mean} {ill} per day{" "}
      </p>
      <p> Lost time: {ms.lost_time} days </p>
      {ms.remaining_pages != null ? (
        <>
          <hr title="Remains" />
          <p>
            {" "}
            Remaining {ill}: {ms.remaining_pages}{" "}
          </p>
          <p> Remaining days: {ms.remaining_days ?? "n/a"} </p>
          <p> Would be completed: {ms.would_be_completed ?? "n/a"} </p>
        </>
      ) : null}
      {ms.max_record && ms.min_record ? (
        <>
          <hr title="Min/max" />
          <p>
            {" "}
            Max: {ms.max_record.count} {ill}, {ms.max_record.date}{" "}
          </p>
          <p>
            {" "}
            Min: {ms.min_record.count} {ill}, {ms.min_record.date}{" "}
          </p>
        </>
      ) : null}
      {nudge ? <p className="page-hint">{nudge}</p> : null}
    </>
  );
}

interface MaterialAnalyticsProps {
  materialId: string;
  isInitiallyOpen?: boolean;
}

/** The strip that divides a card: opened, it loads the statistics of the material. */
export function MaterialAnalytics({ materialId, isInitiallyOpen = false }: MaterialAnalyticsProps) {
  const [isOpen, setIsOpen] = useState(isInitiallyOpen);
  const query = useMaterialAnalytics(isOpen ? materialId : null);

  return (
    <details
      className="material-analytics"
      open={isOpen}
      onToggle={(event) => {
        setIsOpen(event.currentTarget.open);
      }}
    >
      <summary>
        <span className="material-analytics__label">Analytics</span>
      </summary>
      {query.isLoading ? <p role="status">Loading the analytics…</p> : null}
      {query.error ? (
        <p className="error" role="alert">
          Could not load the analytics: {errorMessage(query.error)}
        </p>
      ) : null}
      {query.data ? <Statistics statistics={query.data.statistics} /> : null}
    </details>
  );
}
