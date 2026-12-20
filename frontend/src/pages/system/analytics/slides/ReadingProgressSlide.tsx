import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { GetReadingProgressResponse } from "../../../../api/schema";
import { BarChart } from "../../../../charts/BarChart";
import { DataTable } from "../../../../charts/DataTable";
import { formatDay, formatFullDay, formatNumber } from "../../../../charts/format";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../../../components/Combobox";
import {
  NO_TITLES,
  useMaterialReadingNow,
  useReadMaterialTitles,
} from "../../../../materials/queries";
import { useReadingProgress } from "../../../../system/queries";
import type { SlideProps } from "../slides";
import { SlideQuery, Stats, Takeaway } from "./SlideParts";

const PERCENT = 100;

function ProgressChart({ progress }: { progress: GetReadingProgressResponse }) {
  const done = progress.days[progress.days.length - 1]?.total ?? 0;
  const left = Math.max(0, progress.pages - done);
  const percent = progress.pages ? Math.round((done / progress.pages) * PERCENT) : 0;

  if (progress.days.length === 0) {
    return (
      <Takeaway>Log the first session of this material and the progress starts here.</Takeaway>
    );
  }

  return (
    <>
      <Takeaway>
        {left > 0
          ? `${percent}% done. ${formatNumber(left)} to the finish.`
          : `Finished: all ${formatNumber(progress.pages)} done.`}
      </Takeaway>

      <BarChart
        bars={progress.days.map((day) => ({
          key: day.date,
          label: formatDay(day.date),
          title: formatFullDay(day.date),
          value: day.total,
        }))}
        unit="in total"
        ariaLabel="Total completed of the material by day"
        referenceLine={{
          value: progress.pages,
          label: `Whole material ${formatNumber(progress.pages)}`,
        }}
      />

      <Stats
        items={[
          { label: "Done", value: formatNumber(done), note: `of ${formatNumber(progress.pages)}` },
          { label: "Progress", value: `${percent}%` },
          { label: "To the finish", value: formatNumber(left) },
        ]}
      />

      <DataTable
        caption="Total completed of the material by day"
        columns={["Date", "Total"]}
        rows={progress.days.map((day) => [formatFullDay(day.date), day.total])}
      />
    </>
  );
}

export function ReadingProgressSlide({ lastDays }: SlideProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const readingNow = useMaterialReadingNow();
  const titlesQuery = useReadMaterialTitles();

  const chosen = (searchParams.get("material_id") ?? "").trim();
  const materialId = chosen || readingNow.data?.material_id || "";
  const query = useReadingProgress(materialId, lastDays);

  const titles = titlesQuery.data?.items ?? NO_TITLES;
  const options = useMemo(
    () => Object.keys(titles).sort((a, b) => (titles[a] ?? "").localeCompare(titles[b] ?? "")),
    [titles],
  );

  const handleChange = useCallback(
    (next: string) => {
      const params = new URLSearchParams(searchParams);
      if (next) params.set("material_id", next);
      else params.delete("material_id");
      setSearchParams(params, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  return (
    <>
      {titlesQuery.error ? (
        <p className="error" role="alert">
          Could not load the materials: {titlesQuery.error.message}
        </p>
      ) : null}
      <div className="slide__control">
        <ComboboxRoot
          options={options}
          value={materialId}
          onChange={handleChange}
          getOptionLabel={(id) => titles[id] ?? ""}
        >
          <ComboboxInput className="input" placeholder="Choose a material" aria-label="Material" />
          <ComboboxList />
        </ComboboxRoot>
      </div>

      {materialId ? (
        <SlideQuery query={query}>{(progress) => <ProgressChart progress={progress} />}</SlideQuery>
      ) : readingNow.isPending ? (
        <p className="slide__loading" role="status">
          Loading the material…
        </p>
      ) : (
        <Takeaway>Choose a material to see its progress.</Takeaway>
      )}
    </>
  );
}
