import { formatTick } from "./format";

const TICK_GAP = 8;
/** Shifts a label down so that its middle, not its baseline, sits on the line. */
export const MIDDLE_DY = "0.32em";
/** From the baseline of the plot down to the labels under it. */
export const AXIS_LABEL_OFFSET = 18;

interface AxisGridProps {
  ticks: readonly number[];
  /** Vertical position of a tick, in pixels. */
  y: (tick: number) => number;
  /** Left and right borders of the plot, in pixels. */
  left: number;
  right: number;
}

/** The horizontal gridlines of a chart with their values on the left. */
export function AxisGrid({ ticks, y, left, right }: AxisGridProps) {
  return (
    <>
      {ticks.map((tick) => (
        <g key={tick}>
          <line className="chart-grid" x1={left} x2={right} y1={y(tick)} y2={y(tick)} />
          <text
            className="chart-tick"
            x={left - TICK_GAP}
            y={y(tick)}
            dy={MIDDLE_DY}
            textAnchor="end"
          >
            {formatTick(tick)}
          </text>
        </g>
      ))}
    </>
  );
}
