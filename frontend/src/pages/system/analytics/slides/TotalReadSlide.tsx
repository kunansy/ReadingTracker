import { useState } from "react";

import type { GetTotalReadResponse, MaterialTypesEnum } from "../../../../api/schema";
import { DataTable } from "../../../../charts/DataTable";
import { formatDay, formatFullDay, formatNumber } from "../../../../charts/format";
import { LineChart, type Series } from "../../../../charts/LineChart";
import { itemsLabelLower } from "../../../../materials/format";
import { useTotalRead } from "../../../../system/queries";
import { MATERIAL_TYPES, TYPE_PLURAL, TYPE_SLOT } from "../materialTypes";
import type { SlideProps } from "../slides";
import { SlideQuery, Takeaway } from "./SlideParts";

type Mode = "growth" | "total";

const MODES: readonly { mode: Mode; label: string }[] = [
  { mode: "growth", label: "Growth in the period" },
  { mode: "total", label: "All-time total" },
];

interface TypeTotals {
  materialType: MaterialTypesEnum;
  totals: readonly number[];
  /** Total on the first day of the span. */
  first: number;
  growth: number;
}

function typeTotals(data: GetTotalReadResponse): TypeTotals[] {
  return MATERIAL_TYPES.flatMap((materialType) => {
    const totals = data.series[materialType] ?? [];
    const first = totals[0];
    const last = totals.at(-1);
    if (first === undefined || last === undefined) {
      return [];
    }
    return [{ materialType, totals, first, growth: last - first }];
  });
}

function TotalReadChart({ data }: { data: GetTotalReadResponse }) {
  const [mode, setMode] = useState<Mode>("growth");
  const types = typeTotals(data);
  const leader = types.reduce<TypeTotals | undefined>(
    (top, type) => (type.growth > (top?.growth ?? 0) ? type : top),
    undefined,
  );

  const series: Series[] = types.map(({ materialType, totals, first }) => ({
    key: materialType,
    name: `${TYPE_PLURAL[materialType]}, ${itemsLabelLower(materialType)}`,
    slot: TYPE_SLOT[materialType],
    values: mode === "growth" ? totals.map((total) => total - first) : totals,
  }));

  if (types.length === 0) {
    return <Takeaway>Log a reading session and the first line starts here.</Takeaway>;
  }

  return (
    <>
      <Takeaway>
        {leader
          ? `${TYPE_PLURAL[leader.materialType]} grew the most: +${formatNumber(leader.growth)} ${itemsLabelLower(leader.materialType)} in ${data.dates.length} days.`
          : `The lines stayed level for these ${data.dates.length} days. The next session moves one up.`}
      </Takeaway>

      <div className="segmented" role="group" aria-label="What the lines show">
        {MODES.map(({ mode: option, label }) => (
          <button
            key={option}
            type="button"
            className="segmented__option"
            aria-pressed={mode === option}
            onClick={() => setMode(option)}
          >
            {label}
          </button>
        ))}
      </div>

      <LineChart
        points={data.dates.map((date) => ({ label: formatDay(date), title: formatFullDay(date) }))}
        series={series}
        scale={mode === "total" ? "log" : "linear"}
        ariaLabel={
          mode === "growth"
            ? `Read since the start of the last ${data.dates.length} days, by material type`
            : "All-time total read, by material type, logarithmic scale"
        }
      />
      {mode === "total" ? (
        <p className="chart-key">Logarithmic scale: each gridline is ten times the one below.</p>
      ) : null}

      <DataTable
        caption="Total read by material type"
        columns={["Date", ...types.map(({ materialType }) => TYPE_PLURAL[materialType])]}
        rows={data.dates.map((date, index) => [
          formatFullDay(date),
          ...types.map(({ totals }) => totals[index] ?? 0),
        ])}
      />
    </>
  );
}

export function TotalReadSlide({ lastDays }: SlideProps) {
  const query = useTotalRead(lastDays);
  return <SlideQuery query={query}>{(data) => <TotalReadChart data={data} />}</SlideQuery>;
}
