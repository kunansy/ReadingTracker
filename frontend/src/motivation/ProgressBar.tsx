import { progressRatio } from "../motion/progressRatio";

import "../styles/progress_bar.css";

interface ProgressBarProps {
  value: number;
  max: number;
  /** The accessible name: what the bar measures. */
  label: string;
  /** What the value reads as, e.g. "12 of 20 notes". */
  valueText: string;
  isComplete?: boolean;
}

export function ProgressBar({
  value,
  max,
  label,
  valueText,
  isComplete = false,
}: ProgressBarProps) {
  const ratio = progressRatio(value, max);
  return (
    <div
      className={`progress-bar${isComplete ? " progress-bar--complete" : ""}`}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(ratio * 100)}
      aria-valuetext={valueText}
    >
      <span className="progress-bar__fill" style={{ transform: `scaleX(${ratio})` }} />
    </div>
  );
}
