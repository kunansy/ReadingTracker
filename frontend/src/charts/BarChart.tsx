import { AXIS_LABEL_OFFSET, AxisGrid } from "./AxisGrid";
import { ChartFrame, useChartFrame } from "./ChartFrame";
import { chartHeight } from "./chartHeight";
import { formatNumber, formatTick } from "./format";
import { labelStep, linearScale } from "./scale";

const MARGIN = { top: 24, right: 12, bottom: 28, left: 44 } as const;
const MAX_BAR_WIDTH = 24;
const BAR_GAP = 2;
const BAR_RADIUS = 4;
const LABEL_WIDTH = 60;
const VALUE_LABELS_UP_TO = 16;
/** From the top of a bar, or from the reference line, up to the label over it. */
const LABEL_LIFT = 6;
const REFERENCE_LABEL_INSET = 4;

export interface Bar {
  key: string;
  /** Short label under the bar. */
  label: string;
  /** Full name of the bar, for the tooltip. */
  title: string;
  value: number;
  isHighlighted?: boolean;
}

export interface ReferenceLine {
  value: number;
  label: string;
}

interface BarChartProps {
  bars: readonly Bar[];
  ariaLabel: string;
  /** What a bar counts, in the plural: "pages". */
  unit: string;
  referenceLine?: ReferenceLine | undefined;
  highlightLabel?: string | undefined;
}

function barPath(x: number, y: number, width: number, height: number): string {
  const radius = Math.min(BAR_RADIUS, width / 2, height);
  return [
    `M${x},${y + height}`,
    `V${y + radius}`,
    `Q${x},${y} ${x + radius},${y}`,
    `H${x + width - radius}`,
    `Q${x + width},${y} ${x + width},${y + radius}`,
    `V${y + height}`,
    "Z",
  ].join(" ");
}

export function BarChart({ bars, ariaLabel, unit, referenceLine, highlightLabel }: BarChartProps) {
  const frame = useChartFrame(bars.length);
  const { width, active, setActive } = frame;

  const height = chartHeight(width);
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = height - MARGIN.top - MARGIN.bottom;
  const baseline = MARGIN.top + plotHeight;

  const max = Math.max(referenceLine?.value ?? 0, ...bars.map((bar) => bar.value));
  const scale = linearScale(max, plotHeight);
  const band = plotWidth / Math.max(bars.length, 1);
  const barWidth = Math.max(1, Math.min(MAX_BAR_WIDTH, band - BAR_GAP));
  const center = (index: number) => MARGIN.left + band * (index + 0.5);

  const step = labelStep(bars.length, Math.floor(plotWidth / LABEL_WIDTH));
  const isLabelled = (index: number) => (bars.length - 1 - index) % step === 0;
  const top = Math.max(0, ...bars.map((bar) => bar.value));
  const best = bars.findIndex((bar) => bar.value === top);
  const hasValueLabel = (index: number, value: number) =>
    value > 0 && (bars.length <= VALUE_LABELS_UP_TO || index === best);

  const activeBar = active === null ? undefined : bars[active];

  const describe = (index: number): string => {
    const bar = bars[index];
    return bar ? `${bar.title}: ${formatNumber(bar.value)} ${unit}` : "";
  };

  return (
    <ChartFrame
      frame={frame}
      height={height}
      ariaLabel={ariaLabel}
      describe={describe}
      readout={
        activeBar && active !== null
          ? {
              x: center(active),
              title: activeBar.title,
              body: (
                <>
                  <p className="chart-tooltip__row">
                    <span className="chart-tooltip__value">{formatNumber(activeBar.value)}</span>{" "}
                    {unit}
                  </p>
                  {activeBar.isHighlighted && highlightLabel ? (
                    <p className="chart-tooltip__note">{highlightLabel}</p>
                  ) : null}
                </>
              ),
            }
          : undefined
      }
    >
      <AxisGrid
        ticks={scale.ticks}
        y={(tick) => baseline - scale.toPosition(tick)}
        left={MARGIN.left}
        right={width - MARGIN.right}
      />

      {bars.map((bar, index) => {
        const barHeight = scale.toPosition(bar.value);
        const x = center(index) - barWidth / 2;
        const classes = [
          "chart-bar",
          bar.isHighlighted ? "chart-bar--highlight" : "",
          index === active ? "is-active" : "",
        ];
        return (
          <g key={bar.key}>
            {bar.value > 0 ? (
              <path
                className={classes.join(" ").trim()}
                d={barPath(x, baseline - barHeight, barWidth, barHeight)}
              />
            ) : null}
            {hasValueLabel(index, bar.value) ? (
              <text
                className="chart-value"
                x={center(index)}
                y={baseline - barHeight - LABEL_LIFT}
                textAnchor="middle"
              >
                {formatTick(bar.value)}
              </text>
            ) : null}
            {isLabelled(index) ? (
              <text
                className="chart-tick"
                x={center(index)}
                y={baseline + AXIS_LABEL_OFFSET}
                textAnchor="middle"
              >
                {bar.label}
              </text>
            ) : null}
            <rect
              className="chart-hit"
              x={MARGIN.left + band * index}
              y={MARGIN.top}
              width={band}
              height={plotHeight + MARGIN.bottom}
              onPointerEnter={() => setActive(index)}
              onPointerDown={() => setActive(index)}
            />
          </g>
        );
      })}

      {referenceLine && referenceLine.value > 0 ? (
        <g>
          <line
            className="chart-reference"
            x1={MARGIN.left}
            x2={width - MARGIN.right}
            y1={baseline - scale.toPosition(referenceLine.value)}
            y2={baseline - scale.toPosition(referenceLine.value)}
          />
          <text
            className="chart-reference-label"
            x={MARGIN.left + REFERENCE_LABEL_INSET}
            y={baseline - scale.toPosition(referenceLine.value) - LABEL_LIFT}
          >
            {referenceLine.label}
          </text>
        </g>
      ) : null}
    </ChartFrame>
  );
}
