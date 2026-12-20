import { useState } from "react";

import { AXIS_LABEL_OFFSET, AxisGrid } from "./AxisGrid";
import { ChartFrame, useChartFrame } from "./ChartFrame";
import { chartHeight } from "./chartHeight";
import { formatNumber } from "./format";
import { labelStep, linearScale, logScale } from "./scale";

const MARGIN = { top: 16, right: 16, bottom: 28, left: 48 } as const;
const LABEL_WIDTH = 64;
const DOT_RADIUS = 4;
/** The sample of a line in the legend: long enough to show a whole dash pattern. */
const SAMPLE = { width: 32, height: 12, inset: 2 } as const;

export interface Series {
  key: string;
  name: string;
  /** Index of the categorical colour slot, from 1. */
  slot: number;
  values: readonly number[];
}

interface Point {
  /** Short label on the axis. */
  label: string;
  /** Full name of the point, for the tooltip. */
  title: string;
}

interface LineChartProps {
  points: readonly Point[];
  series: readonly Series[];
  ariaLabel: string;
  scale?: "linear" | "log";
}

export function LineChart({
  points,
  series,
  ariaLabel,
  scale: scaleKind = "linear",
}: LineChartProps) {
  const frame = useChartFrame(points.length);
  const { width, active, setActive } = frame;
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());

  const visible = series.filter((line) => !hidden.has(line.key));
  const height = chartHeight(width);
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = height - MARGIN.top - MARGIN.bottom;
  const baseline = MARGIN.top + plotHeight;

  const values = visible.flatMap((line) => line.values);
  const max = Math.max(0, ...values);
  const scale =
    scaleKind === "log"
      ? logScale(Math.min(max, ...values), max, plotHeight)
      : linearScale(max, plotHeight);

  const gap = points.length > 1 ? plotWidth / (points.length - 1) : 0;
  const x = (index: number) =>
    points.length > 1 ? MARGIN.left + gap * index : MARGIN.left + plotWidth / 2;
  const y = (value: number) => baseline - scale.toPosition(value);
  const step = labelStep(points.length, Math.floor(plotWidth / LABEL_WIDTH));
  const isLabelled = (index: number) => (points.length - 1 - index) % step === 0;

  const toggle = (key: string) => {
    setHidden((current) => {
      const next = new Set(current);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  };

  const indexAt = (offset: number) => Math.round((offset - MARGIN.left) / (gap || 1));

  const activePoint = active === null ? undefined : points[active];

  const describe = (index: number): string =>
    [
      points[index]?.title ?? "",
      ...visible.map((line) => `${line.name} ${formatNumber(line.values[index] ?? 0)}`),
    ].join(", ");

  return (
    <div className="chart-with-legend">
      <ul className="chart-legend" aria-label="Series">
        {series.map((line) => (
          <li key={line.key}>
            <button
              type="button"
              className="chart-legend__item"
              aria-pressed={!hidden.has(line.key)}
              onClick={() => toggle(line.key)}
            >
              <svg
                className={`chart-sample chart-series-${line.slot}`}
                width={SAMPLE.width}
                height={SAMPLE.height}
                aria-hidden="true"
              >
                <line
                  className="chart-line"
                  x1={SAMPLE.inset}
                  x2={SAMPLE.width - SAMPLE.inset}
                  y1={SAMPLE.height / 2}
                  y2={SAMPLE.height / 2}
                />
              </svg>
              {line.name}
            </button>
          </li>
        ))}
      </ul>

      <ChartFrame
        frame={frame}
        height={height}
        ariaLabel={ariaLabel}
        describe={describe}
        onPointerAt={(offset) => setActive(indexAt(offset))}
        readout={
          activePoint && active !== null
            ? {
                x: x(active),
                title: activePoint.title,
                body: visible.map((line) => (
                  <p key={line.key} className="chart-tooltip__row">
                    <span className={`chart-swatch chart-series-${line.slot}`} aria-hidden="true" />
                    {line.name}
                    <span className="chart-tooltip__value">
                      {formatNumber(line.values[active] ?? 0)}
                    </span>
                  </p>
                )),
              }
            : undefined
        }
      >
        <AxisGrid ticks={scale.ticks} y={y} left={MARGIN.left} right={width - MARGIN.right} />

        {points.map((point, index) =>
          isLabelled(index) ? (
            <text
              key={point.title}
              className="chart-tick"
              x={x(index)}
              y={baseline + AXIS_LABEL_OFFSET}
              textAnchor={index === points.length - 1 ? "end" : "middle"}
            >
              {point.label}
            </text>
          ) : null,
        )}

        {active !== null ? (
          <line
            className="chart-crosshair"
            x1={x(active)}
            x2={x(active)}
            y1={MARGIN.top}
            y2={baseline}
          />
        ) : null}

        {visible.map((line) => (
          <g key={line.key} className={`chart-series-${line.slot}`}>
            <polyline
              className="chart-line"
              points={line.values.map((value, index) => `${x(index)},${y(value)}`).join(" ")}
            />
            <circle
              className="chart-dot"
              cx={x(active ?? line.values.length - 1)}
              cy={y(line.values[active ?? line.values.length - 1] ?? 0)}
              r={DOT_RADIUS}
            />
          </g>
        ))}
      </ChartFrame>
    </div>
  );
}
