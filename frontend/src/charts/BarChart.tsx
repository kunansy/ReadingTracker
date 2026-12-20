import { ChartTooltip } from "./ChartTooltip";
import { formatNumber, formatTick } from "./format";
import { labelStep, linearScale } from "./scale";
import { leaveUnlessTouch, useActiveIndex } from "./useActiveIndex";
import { useElementWidth } from "./useElementWidth";

const MARGIN = { top: 24, right: 12, bottom: 28, left: 44 } as const;
const MAX_BAR_WIDTH = 24;
const BAR_GAP = 2;
const BAR_RADIUS = 4;
const LABEL_WIDTH = 60;
const VALUE_LABELS_UP_TO = 16;
const ASPECT = 0.5;
const MIN_HEIGHT = 220;
const MAX_HEIGHT = 460;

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
  referenceLine?: ReferenceLine;
  highlightLabel?: string;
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
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const { active, setActive, onKeyDown, onFocus, onBlur, cursor } = useActiveIndex(bars.length);

  const height = Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, width * ASPECT));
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
    <div
      ref={ref}
      className="chart"
      role="slider"
      tabIndex={0}
      aria-label={ariaLabel}
      aria-orientation="horizontal"
      aria-valuemin={0}
      aria-valuemax={Math.max(bars.length - 1, 0)}
      aria-valuenow={cursor}
      aria-valuetext={describe(cursor)}
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      onBlur={onBlur}
      onPointerLeave={(event) => leaveUnlessTouch(event, setActive)}
    >
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        {scale.ticks.map((tick) => {
          const y = baseline - scale.toPosition(tick);
          return (
            <g key={tick}>
              <line
                className="chart-grid"
                x1={MARGIN.left}
                x2={width - MARGIN.right}
                y1={y}
                y2={y}
              />
              <text className="chart-tick" x={MARGIN.left - 8} y={y} dy="0.32em" textAnchor="end">
                {formatTick(tick)}
              </text>
            </g>
          );
        })}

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
                  y={baseline - barHeight - 6}
                  textAnchor="middle"
                >
                  {formatTick(bar.value)}
                </text>
              ) : null}
              {isLabelled(index) ? (
                <text
                  className="chart-tick"
                  x={center(index)}
                  y={baseline + 18}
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
              x={MARGIN.left + 4}
              y={baseline - scale.toPosition(referenceLine.value) - 6}
            >
              {referenceLine.label}
            </text>
          </g>
        ) : null}
      </svg>

      {activeBar && active !== null ? (
        <ChartTooltip x={center(active)} chartWidth={width} title={activeBar.title}>
          <p className="chart-tooltip__row">
            <span className="chart-tooltip__value">{formatNumber(activeBar.value)}</span> {unit}
          </p>
          {activeBar.isHighlighted && highlightLabel ? (
            <p className="chart-tooltip__note">{highlightLabel}</p>
          ) : null}
        </ChartTooltip>
      ) : null}
    </div>
  );
}
