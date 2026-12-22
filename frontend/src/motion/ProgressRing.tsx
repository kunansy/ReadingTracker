const DEFAULT_SIZE_PX = 44;
const ROOT_FONT_PX = 16;
const VIEW_BOX = 36;
const STROKE_WIDTH = 4;
const RADIUS = (VIEW_BOX - STROKE_WIDTH) / 2;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const CENTER = VIEW_BOX / 2;

interface ProgressRingProps {
  value: number;
  max: number;
  /** The accessible name, such as "Daily goal: 35 of 40 pages". */
  label: string;
  /** The diameter in CSS pixels at a 16px root; it scales with the root font size. */
  size?: number;
}

export function progressRatio(value: number, max: number): number {
  if (max <= 0 || Number.isNaN(value) || Number.isNaN(max)) {
    return 0;
  }
  return Math.min(Math.max(value / max, 0), 1);
}

export function ProgressRing({ value, max, label, size = DEFAULT_SIZE_PX }: ProgressRingProps) {
  const ratio = progressRatio(value, max);
  const isComplete = max > 0 && value >= max;
  const side = `${size / ROOT_FONT_PX}rem`;

  return (
    <svg
      className={`progress-ring${isComplete ? " progress-ring--complete" : ""}`}
      role="img"
      aria-label={label}
      viewBox={`0 0 ${VIEW_BOX} ${VIEW_BOX}`}
      style={{ width: side, height: side }}
    >
      <circle
        className="progress-ring__track"
        cx={CENTER}
        cy={CENTER}
        r={RADIUS}
        strokeWidth={STROKE_WIDTH}
      />
      <circle
        className="progress-ring__arc"
        cx={CENTER}
        cy={CENTER}
        r={RADIUS}
        strokeWidth={STROKE_WIDTH}
        strokeDasharray={CIRCUMFERENCE}
        strokeDashoffset={CIRCUMFERENCE * (1 - ratio)}
      />
    </svg>
  );
}
