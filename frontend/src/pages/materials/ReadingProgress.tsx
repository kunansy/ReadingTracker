import type { ReadingProgressItem } from "../../api/schema";
import { ProgressBar } from "../../motivation/ProgressBar";
import { readingHint } from "../../motivation/pageHints";

interface ReadingProgressProps {
  title: string;
  /** The plural name of what the material counts: "pages", "lectures". */
  unit: string;
  /** Nothing until the progress arrives: its place is kept, so that the card does not jump. */
  progress: ReadingProgressItem | undefined;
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
        <div className="progress-bar" />
        <ReadingHint hint={null} />
      </div>
    );
  }

  const hint = readingHint(progress.remaining_pages, progress.remaining_days, unit);
  return (
    <div className="reading-progress">
      <ProgressBar
        value={progress.percent_completed}
        max={100}
        label={`Read: ${title}`}
        valueText={`${progress.percent_completed}% read`}
      />
      <ReadingHint hint={hint} />
    </div>
  );
}
