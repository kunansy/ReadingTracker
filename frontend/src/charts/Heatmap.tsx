import { ChartTooltip } from "./ChartTooltip";
import { addDays, formatFullDay, formatShortMonth, parseDay, plural } from "./format";
import { leaveUnlessTouch, useActiveIndex } from "./useActiveIndex";
import { useElementWidth } from "./useElementWidth";

const DAYS_IN_WEEK = 7;
const LEFT = 32;
const TOP = 20;
const GAP = 3;
const ROW_GAP = 12;
const MIN_CELL = 11;
const MAX_CELL = 20;
const LEVELS = 4;
const WEEKDAY_LABELS: Readonly<Record<number, string>> = { 0: "Mon", 2: "Wed", 4: "Fri" };

export interface HeatmapDay {
  date: string;
  pages: number;
  notes: number;
}

interface HeatmapProps {
  /** First and last day, ISO dates; the last one is today. */
  start: string;
  stop: string;
  /** The days with something in them, in any order. */
  days: readonly HeatmapDay[];
  ariaLabel: string;
}

/** Monday is 0. */
function weekday(isoDate: string): number {
  return (parseDay(isoDate).getUTCDay() + 6) % DAYS_IN_WEEK;
}

function daysBetween(start: string, stop: string): number {
  return Math.round((parseDay(stop).getTime() - parseDay(start).getTime()) / 86_400_000);
}

/** Upper borders of the levels: quartiles of the days with pages. */
export function levelBorders(pages: readonly number[]): number[] {
  const sorted = pages.filter((amount) => amount > 0).sort((a, b) => a - b);
  if (sorted.length === 0) {
    return [];
  }
  return Array.from(
    { length: LEVELS },
    (_, level) => sorted[Math.ceil(((level + 1) / LEVELS) * sorted.length) - 1] ?? 0,
  );
}

export function levelOf(pages: number, borders: readonly number[]): number {
  if (pages <= 0) {
    return 0;
  }
  const border = borders.find((candidate) => pages <= candidate);
  // Few days of reading repeat a border: the last of the equal ones, so the best day is the darkest.
  return border === undefined ? LEVELS : borders.lastIndexOf(border) + 1;
}

export function Heatmap({ start, stop, days, ariaLabel }: HeatmapProps) {
  const [ref, width] = useElementWidth<HTMLDivElement>();

  const weeks = Math.ceil((daysBetween(start, stop) + 1 + weekday(start)) / DAYS_IN_WEEK);
  const fitting = Math.max(1, Math.floor((width - LEFT) / (MIN_CELL + GAP)));
  // A narrow screen folds the year into rows of weeks instead of cutting it.
  const rows = Math.ceil(weeks / fitting);
  const weeksInRow = Math.ceil(weeks / rows);
  const cell = Math.min(MAX_CELL, (width - LEFT) / weeksInRow - GAP);
  const pitch = cell + GAP;
  const rowHeight = TOP + DAYS_IN_WEEK * pitch;

  // The grid ends on the week of `stop` and starts on a Monday.
  const lastMonday = addDays(stop, -weekday(stop));
  const first = addDays(lastMonday, -(weeks - 1) * DAYS_IN_WEEK);
  const count = daysBetween(first, stop) + 1;
  const byDate = new Map(days.map((day) => [day.date, day]));
  const grid = Array.from({ length: count }, (_, index) => {
    const date = addDays(first, index);
    return byDate.get(date) ?? { date, pages: 0, notes: 0 };
  });
  const borders = levelBorders(days.map((day) => day.pages));

  const { active, setActive, onKeyDown, onFocus, onBlur, cursor } = useActiveIndex(grid.length);
  const week = (index: number) => Math.floor(index / DAYS_IN_WEEK);
  const column = (index: number) => week(index) % weeksInRow;
  const rowTop = (row: number) => row * (rowHeight + ROW_GAP);
  const x = (index: number) => LEFT + column(index) * pitch;
  const y = (index: number) =>
    rowTop(Math.floor(week(index) / weeksInRow)) + TOP + (index % DAYS_IN_WEEK) * pitch;
  const height = rowTop(rows - 1) + rowHeight;
  const activeDay = active === null ? undefined : grid[active];

  const describe = (index: number): string => {
    const day = grid[index];
    return day
      ? `${formatFullDay(day.date)}: ${plural(day.pages, "page")}, ${plural(day.notes, "note")}`
      : "";
  };

  return (
    <div className="chart-with-legend">
      <div
        ref={ref}
        className="chart"
        role="slider"
        tabIndex={0}
        aria-label={ariaLabel}
        aria-orientation="horizontal"
        aria-valuemin={0}
        aria-valuemax={Math.max(grid.length - 1, 0)}
        aria-valuenow={cursor}
        aria-valuetext={describe(cursor)}
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        onBlur={onBlur}
        onPointerLeave={(event) => leaveUnlessTouch(event, setActive)}
      >
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
          {Array.from({ length: rows }, (_, row) =>
            Object.entries(WEEKDAY_LABELS).map(([day, label]) => (
              <text
                key={`${row}-${label}`}
                className="chart-tick"
                x={0}
                y={rowTop(row) + TOP + Number(day) * pitch + cell / 2}
                dy="0.32em"
              >
                {label}
              </text>
            )),
          )}

          {grid.map((day, index) => {
            const isMonthStart =
              index % DAYS_IN_WEEK === 0 && Number(day.date.slice(8)) <= DAYS_IN_WEEK;
            return (
              <g key={day.date}>
                {isMonthStart && column(index) < weeksInRow - 1 ? (
                  <text className="chart-tick" x={x(index)} y={y(index) - 8}>
                    {formatShortMonth(day.date)}
                  </text>
                ) : null}
                <rect
                  className={`heatmap-cell heatmap-level-${levelOf(day.pages, borders)}${
                    index === active ? " is-active" : ""
                  }`}
                  x={x(index)}
                  y={y(index)}
                  width={cell}
                  height={cell}
                  rx={3}
                  onPointerEnter={() => setActive(index)}
                  onPointerDown={() => setActive(index)}
                />
                {day.notes > 0 ? (
                  <circle
                    className="heatmap-note"
                    cx={x(index) + cell / 2}
                    cy={y(index) + cell / 2}
                    r={cell / 5}
                  />
                ) : null}
              </g>
            );
          })}
        </svg>

        {activeDay && active !== null ? (
          <ChartTooltip
            x={x(active) + cell / 2}
            chartWidth={width}
            title={formatFullDay(activeDay.date)}
          >
            <p className="chart-tooltip__row">{plural(activeDay.pages, "page")}</p>
            {activeDay.notes > 0 ? (
              <p className="chart-tooltip__row">{plural(activeDay.notes, "note")}</p>
            ) : null}
          </ChartTooltip>
        ) : null}
      </div>

      <p className="heatmap-legend">
        Fewer pages
        {Array.from({ length: LEVELS + 1 }, (_, level) => (
          <span
            key={level}
            className={`heatmap-swatch heatmap-level-${level}`}
            aria-hidden="true"
          />
        ))}
        More pages
        <span className="heatmap-legend__note">
          <span className="heatmap-swatch heatmap-swatch--note" aria-hidden="true" />A day with a
          note
        </span>
      </p>
    </div>
  );
}
