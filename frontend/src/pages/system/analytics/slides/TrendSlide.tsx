import type { GetTrendResponse, TrendKind } from "../../../../api/schema";
import { BarChart } from "../../../../charts/BarChart";
import { DataTable } from "../../../../charts/DataTable";
import { formatFullDay, formatNumber, plural } from "../../../../charts/format";
import { useTrend } from "../../../../system/queries";
import { bucketDays, type Granularity } from "../bucket";
import type { SlideProps } from "../slides";
import { SlideQuery, Stats, Takeaway } from "./SlideParts";

interface TrendCopy {
  /** What a bar counts: singular and plural. */
  unit: readonly [string, string];
  /** The next step, shown while the span is empty. */
  invitation: string;
  highlightLabel?: string;
}

const COPY: Readonly<Record<TrendKind, TrendCopy>> = {
  reading: {
    unit: ["page", "pages"],
    invitation: "Log a reading session and the first bar appears here.",
    highlightLabel: "A material was completed",
  },
  notes: {
    unit: ["note", "notes"],
    invitation: "One note today starts this chart.",
  },
  completed_materials: {
    unit: ["material", "materials"],
    invitation: "The next material you finish lands here.",
  },
  repeated_materials: {
    unit: ["repeat", "repeats"],
    invitation: "Repeat a material and it shows up here.",
  },
  outlined_materials: {
    unit: ["outline", "outlines"],
    invitation: "Outline a finished material and it shows up here.",
  },
};

const PER: Readonly<Record<Granularity, string>> = {
  day: "per day",
  week: "per week",
  month: "per month",
};

function TrendChart({ trend, kind }: { trend: GetTrendResponse; kind: TrendKind }) {
  const copy = COPY[kind];
  const [singular, pluralUnit] = copy.unit;
  const { summary, days } = trend;
  const { bars, granularity } = bucketDays(days);

  return (
    <>
      <Takeaway>
        {summary.total > 0
          ? `${plural(summary.total, singular, pluralUnit)} in the last ${plural(days.length, "day")}, on ${plural(summary.active_days, "day")} of them.`
          : copy.invitation}
      </Takeaway>

      <BarChart
        bars={bars}
        unit={pluralUnit}
        ariaLabel={`${pluralUnit} ${PER[granularity]}, last ${days.length} days`}
        highlightLabel={copy.highlightLabel}
        referenceLine={
          granularity === "day" && summary.active_days > 1
            ? {
                value: summary.typical_day,
                label: `Typical day ${formatNumber(summary.typical_day)}`,
              }
            : undefined
        }
      />
      {copy.highlightLabel && days.some((day) => day.has_completion) ? (
        <p className="chart-key">
          <span className="chart-swatch chart-swatch--highlight" aria-hidden="true" />
          {copy.highlightLabel}
        </p>
      ) : null}

      <Stats
        items={[
          { label: "Total", value: formatNumber(summary.total) },
          {
            label: "Active days",
            value: formatNumber(summary.active_days),
            note: `of ${days.length}`,
          },
          { label: "Typical day", value: formatNumber(summary.typical_day) },
          ...(summary.best_day
            ? [
                {
                  label: "Best day",
                  value: formatNumber(summary.best_day.amount),
                  note: formatFullDay(summary.best_day.date),
                },
              ]
            : []),
        ]}
      />

      <DataTable
        caption={`${pluralUnit} ${PER[granularity]}`}
        columns={["Date", pluralUnit]}
        rows={bars.map((bar) => [bar.title, bar.value])}
      />
    </>
  );
}

export function TrendSlide({ kind, lastDays }: SlideProps & { kind: TrendKind }) {
  const query = useTrend(kind, lastDays);
  return (
    <SlideQuery query={query}>{(trend) => <TrendChart trend={trend} kind={kind} />}</SlideQuery>
  );
}
