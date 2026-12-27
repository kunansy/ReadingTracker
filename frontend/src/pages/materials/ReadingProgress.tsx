import { ProgressBar } from "../../motivation/ProgressBar";
import { readingHint } from "../../motivation/pageHints";

import "../../styles/materials/reading_progress.css";

export interface ReadingProgressValue {
  percent: number;
  remainingPages: number;
  /** Not known for a reread. */
  remainingDays: number | null;
}

interface ReadingProgressProps {
  title: string;
  /** The plural name of what the material counts: "pages", "lectures". */
  unit: string;
  /** Nothing until the progress arrives: its place is kept, so that the card does not jump. */
  progress: ReadingProgressValue | undefined;
}

/** A line without a hint still takes its place: the height of a card must not depend on it. */
function ReadingHint({ hint }: { hint: string | null }) {
  if (!hint) {
    return (
      <p className="page-hint reading-progress__no-hint" aria-hidden="true">
        &nbsp;
      </p>
    );
  }
  return <p className="page-hint">{hint}</p>;
}

export function ReadingProgress({ title, unit, progress }: ReadingProgressProps) {
  if (!progress) {
    return (
      <div className="reading-progress reading-progress--pending" aria-hidden="true">
        <div className="reading-progress__bar">
          <div className="progress-bar" />
          <span className="reading-progress__percent">&nbsp;</span>
        </div>
        <ReadingHint hint={null} />
      </div>
    );
  }

  const hint = readingHint(progress.remainingPages, progress.remainingDays, unit);
  return (
    <div className="reading-progress">
      <div className="reading-progress__bar">
        <ProgressBar
          value={progress.percent}
          max={100}
          label={`Read: ${title}`}
          valueText={`${progress.percent}% read`}
        />
        <span className="reading-progress__percent" aria-hidden="true">
          {progress.percent}%
        </span>
      </div>
      <ReadingHint hint={hint} />
    </div>
  );
}
