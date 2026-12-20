import type { GetNoteDensityResponse, MonthDensity } from "../../../../api/schema";
import { BarChart } from "../../../../charts/BarChart";
import { DataTable } from "../../../../charts/DataTable";
import { formatMonth, formatNumber, formatShortMonth } from "../../../../charts/format";
import { itemsLabelLower } from "../../../../materials/format";
import { useNoteDensity } from "../../../../system/queries";
import { TYPE_PLURAL } from "../materialTypes";
import { SlideQuery, Stats, Takeaway } from "./SlideParts";

function DensityChart({ density }: { density: GetNoteDensityResponse }) {
  const best = density.months.reduce<MonthDensity | undefined>(
    (top, month) => (month.notes_per_100_pages > (top?.notes_per_100_pages ?? 0) ? month : top),
    undefined,
  );

  return (
    <>
      <Takeaway>
        {best
          ? `Best month: ${formatNumber(best.notes_per_100_pages)} notes per 100 pages in ${formatMonth(best.month)}.`
          : "Write a note about what you read this month and the first bar appears."}
      </Takeaway>

      <BarChart
        bars={density.months.map((month) => ({
          key: month.month,
          label: formatShortMonth(month.month),
          title: formatMonth(month.month),
          value: month.notes_per_100_pages,
          isHighlighted: month.month === best?.month,
        }))}
        unit="notes per 100 pages"
        ariaLabel="Notes per 100 pages read, by month"
        highlightLabel="Your best month"
      />
      {best ? (
        <p className="chart-key">
          <span className="chart-swatch chart-swatch--highlight" aria-hidden="true" />
          Your best month
        </p>
      ) : null}

      <Stats
        items={density.by_type.map((type) => ({
          label: TYPE_PLURAL[type.material_type],
          value: formatNumber(type.notes_per_100_pages),
          note: `per 100 ${itemsLabelLower(type.material_type)}`,
        }))}
      />

      <DataTable
        caption="Notes against pages read, by month"
        columns={["Month", "Notes", "Pages", "Notes per 100 pages"]}
        rows={density.months.map((month) => [
          formatMonth(month.month),
          month.notes,
          month.pages,
          month.notes_per_100_pages,
        ])}
      />
    </>
  );
}

export function NoteDensitySlide() {
  const query = useNoteDensity();
  return <SlideQuery query={query}>{(density) => <DensityChart density={density} />}</SlideQuery>;
}
