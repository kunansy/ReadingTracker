import { useState } from "react";

import { ChartTooltip } from "./ChartTooltip";
import { formatNumber, formatTick } from "./format";
import { labelStep, linearScale, logScale } from "./scale";
import { leaveUnlessTouch, useActiveIndex } from "./useActiveIndex";
import { useElementWidth } from "./useElementWidth";

const MARGIN = { top: 16, right: 16, bottom: 28, left: 48 } as const;
const LABEL_WIDTH = 64;
const ASPECT = 0.5;
const MIN_HEIGHT = 220;
const MAX_HEIGHT = 460;
const DOT_RADIUS = 4;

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
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const { active, setActive, onKeyDown, onFocus, onBlur, cursor } = useActiveIndex(points.length);

  const visible = series.filter((line) => !hidden.has(line.key));
  const height = Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, width * ASPECT));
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

  const indexAt = (clientX: number, left: number) =>
    Math.min(
      points.length - 1,
      Math.max(0, Math.round((clientX - left - MARGIN.left) / (gap || 1))),
    );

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
              <span className={`chart-swatch chart-series-${line.slot}`} aria-hidden="true" />
              {line.name}
            </button>
          </li>
        ))}
      </ul>

      <div
        ref={ref}
        className="chart"
        role="slider"
        tabIndex={0}
        aria-label={ariaLabel}
        aria-orientation="horizontal"
        aria-valuemin={0}
        aria-valuemax={Math.max(points.length - 1, 0)}
        aria-valuenow={cursor}
        aria-valuetext={describe(cursor)}
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        onBlur={onBlur}
        onPointerLeave={(event) => leaveUnlessTouch(event, setActive)}
        onPointerMove={(event) =>
          setActive(indexAt(event.clientX, event.currentTarget.getBoundingClientRect().left))
        }
      >
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
          {scale.ticks.map((tick) => (
            <g key={tick}>
              <line
                className="chart-grid"
                x1={MARGIN.left}
                x2={width - MARGIN.right}
                y1={y(tick)}
                y2={y(tick)}
              />
              <text
                className="chart-tick"
                x={MARGIN.left - 8}
                y={y(tick)}
                dy="0.32em"
                textAnchor="end"
              >
                {formatTick(tick)}
              </text>
            </g>
          ))}

          {points.map((point, index) =>
            isLabelled(index) ? (
              <text
                key={point.title}
                className="chart-tick"
                x={x(index)}
                y={baseline + 18}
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
        </svg>

        {active !== null && points[active] ? (
          <ChartTooltip x={x(active)} chartWidth={width} title={points[active].title}>
            {visible.map((line) => (
              <p key={line.key} className="chart-tooltip__row">
                <span className={`chart-swatch chart-series-${line.slot}`} aria-hidden="true" />
                {line.name}
                <span className="chart-tooltip__value">
                  {formatNumber(line.values[active] ?? 0)}
                </span>
              </p>
            ))}
          </ChartTooltip>
        ) : null}
      </div>
    </div>
  );
}
