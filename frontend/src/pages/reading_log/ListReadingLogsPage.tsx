import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";

import { errorMessage, PAGE_SIZE } from "../../api/client";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { QueryStateFromResult } from "../../components/QueryState";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useReadMaterialTitles } from "../../materials/queries";
import { readingLogListOptions, readReadingLogFilters } from "../../reading_log/queries";
import { staggerStyle } from "../../motion/stagger";

export function ListReadingLogsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const chosen = readReadingLogFilters(searchParams);
  const { materialId, fromDate, toDate } = chosen;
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

  const materialsTitlesQ = useReadMaterialTitles();

  const logsQ = useQuery({
    ...readingLogListOptions(chosen, pagination.cursor, pagination.order),
    placeholderData: keepPreviousData,
  });

  const renderForm = (materialsTitles: NonNullable<typeof materialsTitlesQ.data>) => (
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
          options={materialsTitles.ids}
          getOptionLabel={(id) => materialsTitles.byId[id] || id}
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
  );

  return (
    <QueryStateFromResult
      query={materialsTitlesQ}
      loading={<p>Loading...</p>}
      errorRenderer={(err) =>
        logsQ.isLoading ? <p>Loading...</p> : <p className="error">Error: {errorMessage(err)}</p>
      }
    >
      {(materialsTitles) => (
        <QueryStateFromResult
          query={logsQ}
          loading={<p>Loading...</p>}
          errorRenderer={(err) => (
            <>
              {renderForm(materialsTitles)}
              <PageLoadError pagination={pagination} error={err} />
              <ScrollArrows />
            </>
          )}
        >
          {(logsData) => (
            <>
              {renderForm(materialsTitles)}
              <PageNav
                pagination={pagination}
                nextToken={logsData.next_token}
                isBusy={logsQ.isPlaceholderData}
              />
              {logsData.items.length === 0 ? (
                <div className="not-found">
                  <p className="message">No reading logs found</p>
                </div>
              ) : null}
              <div>
                {logsData.items.map((item, index) => {
                  const title = materialsTitles.byId[item.material_id] ?? "";
                  return (
                    <div
                      key={item.log_id}
                      className="record hover motion-rise-in"
                      id={item.log_id}
                      style={staggerStyle(index)}
                    >
                      <p className="little-text">
                        {" "}
                        {pagination.offset + index + 1} / {logsData.total_count}{" "}
                        {item.reread_id ? <span className="record__reread">reread</span> : null}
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
                nextToken={logsData.next_token}
                isBusy={logsQ.isPlaceholderData}
              />
              <ScrollArrows />
            </>
          )}
        </QueryStateFromResult>
      )}
    </QueryStateFromResult>
  );
}
