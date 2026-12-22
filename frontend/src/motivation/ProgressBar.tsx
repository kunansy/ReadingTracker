interface ProgressBarProps {
  value: number;
  max: number;
  /** The accessible name: what the bar measures. */
  label: string;
  /** What the value reads as, e.g. "12 of 20 notes". */
  valueText: string;
  isComplete?: boolean;
}

export function progressRatio(value: number, max: number): number {
  if (max <= 0 || !Number.isFinite(value)) {
    return 0;
  }
  return Math.min(1, Math.max(0, value / max));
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
