import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useSearchParams, useLocation, useNavigate } from "react-router-dom";

import { api, errorMessage, unwrap } from "../../api/client";
import { isUuid } from "../../utils/isUuid";
import { dateInputValue } from "../../utils/dateInputValue";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import {
  materialKeys,
  useMaterialReadingNow,
  useReadingMaterialTitles,
  useRereadingMaterialTitles,
} from "../../materials/queries";
import { sortTitles } from "../../materials/titles";
import { REREADING_PATH } from "../../materials/routes";
import { readingLogKeys } from "../../reading_log/queries";
import { statePath } from "../../utils/statePath";
import { READING_LOG_COUNT_MIN } from "../../api/constraints";
import { useCelebration } from "../../motivation/useCelebration";
import { logHint } from "../../motivation/pageHints";
import { useOverview } from "../../system/queries";

const READING_PATH = "/materials/reading";

interface HintButtonProps {
  label: string;
  value: string | undefined;
  current: string;
  showValue?: boolean;
  onPick: (value: string) => void;
}

function HintButton({ label, value, current, showValue = false, onPick }: HintButtonProps) {
  return (
    <button
      type="button"
      className="hint-button"
      data-active={value === current}
      disabled={value === undefined}
      onClick={() => {
        if (value !== undefined) onPick(value);
      }}
    >
      {label}
      {showValue && value !== undefined ? <span className="hint-value">{value}</span> : null}
    </button>
  );
}

export function AddReadingLogPage() {
  const [searchParams] = useSearchParams();
  const initialMaterial = searchParams.get("material_id");

  return <AddReadingLogForm key={initialMaterial ?? ""} initialMaterial={initialMaterial} />;
}

function AddReadingLogForm({ initialMaterial }: { initialMaterial: string | null }) {
  const [chosenMaterial, setChosenMaterial] = useState<string | null>(null);
  const [date, setDate] = useState(() => dateInputValue());
  const [count, setCount] = useState("");
  const [error, setError] = useState<string | null>(null);

  const qc = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();

  const materialReadingNowQ = useMaterialReadingNow();
  const materialId = chosenMaterial || initialMaterial || materialReadingNowQ.data?.material_id;

  const completionQ = useQuery({
    queryKey: materialKeys.completionInfo(materialId ?? ""),
    queryFn:
      materialId && isUuid(materialId)
        ? () =>
            unwrap(
              api.GET("/api/v1/materials/{material_id}/completion-info", {
                params: { path: { material_id: materialId } },
              }),
            )
        : skipToken,
  });

  const readingMaterialsTitlesQ = useReadingMaterialTitles();
  const rereadingMaterialsTitlesQ = useRereadingMaterialTitles();

  const materialCompletionInfo = completionQ.data;

  const celebrate = useCelebration();
  const overviewQ = useOverview();
  const addMut = useMutation({
    mutationFn: async () => {
      if (!materialId || !isUuid(materialId)) {
        throw new Error("Choose a valid material (UUID)");
      }
      return unwrap(
        api.POST("/api/v1/reading_logs/", {
          body: { material_id: materialId, date, count: Number(count) },
        }),
      );
    },
    onSuccess: (_) => {
      setError(null);
      void celebrate("log");
      setCount("");
      setDate("");

      void qc.invalidateQueries({ queryKey: readingLogKeys.all });
      void qc.invalidateQueries({ queryKey: materialKeys.all });
      navigate(statePath(location.state, fallbackPath));
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  const pagesTotal = materialCompletionInfo?.material_pages;
  const pagesRemain = materialCompletionInfo
    ? materialCompletionInfo.material_pages - materialCompletionInfo.pages_read
    : undefined;
  const hasReadingLogs = (materialCompletionInfo?.pages_read ?? 0) > 0;
  const allHint = pagesTotal === undefined ? undefined : String(pagesTotal);
  const remainsHint =
    pagesRemain === undefined || pagesRemain <= 0 ? undefined : String(pagesRemain);

  const readingTitles = readingMaterialsTitlesQ.data?.byId;
  const rereadingTitles = rereadingMaterialsTitlesQ.data?.byId;
  const titles = useMemo(
    () => sortTitles({ ...readingTitles, ...rereadingTitles }),
    [readingTitles, rereadingTitles],
  );
  const isRereading = (id: string): boolean =>
    rereadingTitles !== undefined && id in rereadingTitles;
  const optionLabel = (id: string): string => {
    const title = titles.byId[id] || id;
    if (isRereading(id)) {
      return `${title} (reread)`;
    }
    return title;
  };
  const isReread = materialId != null && isRereading(materialId);
  let fallbackPath = READING_PATH;
  if (isReread) {
    fallbackPath = REREADING_PATH;
  }

  if (
    materialReadingNowQ.isLoading ||
    completionQ.isLoading ||
    readingMaterialsTitlesQ.isLoading ||
    rereadingMaterialsTitlesQ.isLoading
  ) {
    return <p>Loading…</p>;
  }
  const hasError =
    materialReadingNowQ.error ||
    readingMaterialsTitlesQ.error ||
    rereadingMaterialsTitlesQ.error ||
    completionQ.error;
  if (hasError) {
    return <p className="error">{hasError.message || "Failed to load data"}</p>;
  }

  const effect = overviewQ.data ? logHint(overviewQ.data) : null;

  return (
    <>
      {effect ? <p className="page-hint page-hint--lead">{effect}</p> : null}
      <div className="form">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            addMut.mutate();
          }}
        >
          <fieldset className="fieldset">
            <legend className="legend"> Add reading log </legend>
            <ComboboxRoot
              options={titles.ids}
              getOptionLabel={optionLabel}
              value={materialId || ""}
              onChange={setChosenMaterial}
            >
              <ComboboxInput
                aria-label="Material"
                placeholder="Choose a material"
                className="input"
                title="ID of the material"
              />
              <ComboboxList />
            </ComboboxRoot>

            {materialCompletionInfo && materialCompletionInfo.material_pages > 0 ? (
              <p className="little-text" id="reading-info" key="reading-info">
                {" "}
                {isReread ? "Reread: " : null}
                {materialCompletionInfo.pages_read} of {materialCompletionInfo.material_pages},{" "}
                {Math.ceil(
                  (materialCompletionInfo.pages_read / materialCompletionInfo.material_pages) * 100,
                )}
                {"%"}
              </p>
            ) : null}

            <input
              aria-label="Date"
              required
              className="input"
              type="date"
              placeholder="Enter the date"
              title="Date of the record"
              value={date}
              onChange={(e) => {
                setDate(e.target.value);
              }}
            />
            <div className="hints" role="group" aria-label="Date shortcuts">
              <HintButton label="today" value={dateInputValue()} current={date} onPick={setDate} />
              <HintButton
                label="yesterday"
                value={dateInputValue(1)}
                current={date}
                onPick={setDate}
              />
            </div>
            <input
              aria-label="Completed items"
              required
              min={READING_LOG_COUNT_MIN}
              step={1}
              inputMode="numeric"
              className="input"
              type="number"
              placeholder="Enter a count of items"
              title="Count of completed items"
              value={count}
              onChange={(e) => {
                setCount(e.target.value);
              }}
            />
            <div className="hints" role="group" aria-label="Count shortcuts">
              {hasReadingLogs ? (
                <HintButton
                  label="remains"
                  value={remainsHint}
                  current={count}
                  showValue
                  onPick={setCount}
                />
              ) : (
                <HintButton
                  label="all"
                  value={allHint}
                  current={count}
                  showValue
                  onPick={setCount}
                />
              )}
            </div>
            <button type="submit" className="submit-button" disabled={addMut.isPending}>
              {addMut.isPending ? "Pending..." : "Add"}
            </button>
          </fieldset>
        </form>
      </div>
      {error ? <p className="error">{error}</p> : null}
    </>
  );
}
