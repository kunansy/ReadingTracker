import { useMemo } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";

import { api, PAGE_SIZE, unwrap } from "../../api/client";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useReadMaterialTitles } from "../../materials/queries";
import { readingLogKeys } from "../../reading_log/queries";
import { NO_TITLES } from "../../materials/queries";
import { staggerStyle } from "../../motion/stagger";

export function ListReadingLogsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const materialId = searchParams.get("material_id") ?? "";
  const fromDate = searchParams.get("from_date") ?? "";
  const toDate = searchParams.get("to_date") ?? "";
  const filters = { material_id: materialId, from_date: fromDate, to_date: toDate };
  const setFilters = (patch: Partial<typeof filters>) => {
    const next = { ...filters, ...patch };
    setSearchParams(Object.fromEntries(Object.entries(next).filter(([, value]) => value)));
  };
  const pagination = useCursorPagination(
    PAGE_SIZE,
    [materialId, fromDate, toDate].join("\u0000"),
    "desc",
  );
  const nextToken = pagination.cursor;

  const materialsTitlesQ = useReadMaterialTitles();

  const logsQ = useQuery({
    queryKey: readingLogKeys.list({
      materialId,
      fromDate,
      toDate,
      nextToken,
      order: pagination.order,
    }),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/reading_logs/", {
          params: {
            query: {
              material_id: materialId || undefined,
              from_date: fromDate || undefined,
              to_date: toDate || undefined,
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order: pagination.order,
            },
          },
        }),
      ),
  });

  const materialsTitles = materialsTitlesQ.data?.items ?? NO_TITLES;
  const data = logsQ.data?.items ?? [];

  const materialOptions = useMemo(() => {
    return Object.keys(materialsTitles).sort((a, b) =>
      (materialsTitles[a] ?? "").localeCompare(materialsTitles[b] ?? ""),
    );
  }, [materialsTitles]);

  if (logsQ.isLoading || materialsTitlesQ.isLoading) {
    return <p>Loading...</p>;
  }

  if (materialsTitlesQ.error) {
    return <p className="error">Error: {materialsTitlesQ.error.message}</p>;
  }

  return (
    <>
      <div className="form">
        <form
          id="search-reading-logs-form"
          action="#"
          method="get"
          onSubmit={(e) => {
            e.preventDefault();
            setFilters({});
          }}
        >
          <ComboboxRoot
            options={materialOptions}
            getOptionLabel={(id) => materialsTitles[id] || id}
            value={materialId}
            clearOnErase
            onChange={(next) => {
              setFilters({ material_id: next });
            }}
          >
            <ComboboxInput
              type="search"
              aria-label="Material"
              placeholder="Choose a material"
              className="input"
              title="ID of the material"
            />
            <ComboboxList />
          </ComboboxRoot>

          <input
            type="date"
            aria-label="From date"
            title="First day, inclusive"
            className="input"
            value={fromDate}
            max={toDate || undefined}
            onChange={(e) => setFilters({ from_date: e.target.value })}
          />
          <input
            type="date"
            aria-label="To date"
            title="Last day, inclusive"
            className="input"
            value={toDate}
            min={fromDate || undefined}
            onChange={(e) => setFilters({ to_date: e.target.value })}
          />

          <button type="submit" className="submit-button">
            {" "}
            Search{" "}
          </button>
        </form>
      </div>

      {logsQ.error ? (
        <PageLoadError pagination={pagination} error={logsQ.error} />
      ) : (
        <>
          <PageNav
            pagination={pagination}
            nextToken={logsQ.data?.next_token}
            isBusy={logsQ.isPlaceholderData}
          />
          {data.length === 0 ? (
            <div className="not-found">
              <p className="message">No reading logs found</p>
            </div>
          ) : null}
          <div>
            {data.map((item, index) => {
              const title = materialsTitles[item.material_id] ?? "";
              return (
                <div
                  key={item.log_id}
                  className="record hover motion-rise-in"
                  id={item.log_id}
                  style={staggerStyle(index)}
                >
                  <p className="little-text">
                    {" "}
                    {pagination.offset + index + 1} / {logsQ.data?.total_count ?? 0}{" "}
                    {item.reread_id ? <span className="material-card__badge">reread</span> : null}
                  </p>
                  <p> Date: {item.date} </p>
                  <p> Title: «{title}» </p>
                  <p> Count: {item.count} </p>
                </div>
              );
            })}
          </div>
          <PageNav
            pagination={pagination}
            nextToken={logsQ.data?.next_token}
            isBusy={logsQ.isPlaceholderData}
          />
        </>
      )}

      <ScrollArrows />
    </>
  );
}
