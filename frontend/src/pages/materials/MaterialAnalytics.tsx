import { useId, useState, type ReactNode } from "react";

import { errorMessage } from "../../api/client";
import type { MaterialStatistics } from "../../api/schema";
import { QueryStateFromResult } from "../../components/QueryState";
import { itemsLabel, itemsLabelLower, rereadDoneLabel, timesLabel } from "../../materials/format";
import { useMaterialAnalytics } from "../../materials/queries";
import { outlineNudge } from "../../motivation/pageHints";
import { MaterialCardFooter } from "./card/MaterialCardFooter";
import { MaterialFacts, type MaterialFact } from "./card/MaterialFacts";

import "../../styles/materials/analytics.css";

function readingFacts(ms: MaterialStatistics): MaterialFact[] {
  const il = itemsLabel(ms.material.material_type);
  const ill = itemsLabelLower(ms.material.material_type);
  const isCompleted = ms.completed_at != null;
  const rereads: MaterialFact[] = [];
  if (ms.rereads_count > 0) {
    rereads.push({
      label: rereadDoneLabel(ms.material.material_type),
      value: timesLabel(ms.rereads_count),
    });
  }
  return [
    { label: isCompleted ? "Was being read" : "Is being read", value: `${ms.duration} days` },
    { label: "Total duration", value: ms.total_reading_duration },
    { label: `${il} completed`, value: `${ms.total} · ${ms.percent_completed}%` },
    { label: "Notes", value: ms.notes_count },
    { label: "Mean", value: `${ms.mean} ${ill} per day` },
    { label: "Lost time", value: `${ms.lost_time} days` },
    ...rereads,
  ];
}

function remainingFacts(ms: MaterialStatistics): MaterialFact[] {
  const il = itemsLabel(ms.material.material_type);
  return [
    { label: `${il} left`, value: ms.remaining_pages },
    { label: "Days left", value: ms.remaining_days ?? "n/a" },
    { label: "Would be completed", value: ms.would_be_completed ?? "n/a" },
  ];
}

function Statistics({ statistics: ms }: { statistics: MaterialStatistics }) {
  const isCompleted = ms.completed_at != null;
  const nudge = isCompleted ? outlineNudge(ms.notes_count, ms.material.is_outlined) : null;
  return (
    <>
      <MaterialFacts facts={readingFacts(ms)} />
      {ms.remaining_pages != null ? (
        <MaterialFacts title="Remains" facts={remainingFacts(ms)} />
      ) : null}
      {nudge ? <p className="page-hint">{nudge}</p> : null}
    </>
  );
}

interface MaterialAnalyticsProps {
  materialId: string;
  /** The id of the title of the card: it tells the toggles of a list apart. */
  describedBy?: string;
  isInitiallyOpen?: boolean;
  /** The action of the card: it shares the footer with the toggle. */
  children?: ReactNode;
}

/** The footer of a card: its toggle loads the statistics of the material and shows them above. */
export function MaterialAnalytics({
  materialId,
  describedBy,
  isInitiallyOpen = false,
  children,
}: MaterialAnalyticsProps) {
  const [isOpen, setIsOpen] = useState(isInitiallyOpen);
  const panelId = useId();
  const query = useMaterialAnalytics(isOpen ? materialId : null);

  return (
    <>
      <div id={panelId} className="material-analytics" hidden={!isOpen}>
        <QueryStateFromResult
          query={query}
          loading={<p role="status">Loading the analytics…</p>}
          errorRenderer={(err) => (
            <p className="error" role="alert">
              Could not load the analytics: {errorMessage(err)}
            </p>
          )}
        >
          {(data) => <Statistics statistics={data.statistics} />}
        </QueryStateFromResult>
      </div>
      <MaterialCardFooter
        toggle={
          <button
            type="button"
            className="material-analytics__toggle"
            aria-expanded={isOpen}
            aria-controls={panelId}
            aria-describedby={describedBy}
            onClick={() => {
              setIsOpen((wasOpen) => !wasOpen);
            }}
          >
            Analytics
          </button>
        }
      >
        {children}
      </MaterialCardFooter>
    </>
  );
}
