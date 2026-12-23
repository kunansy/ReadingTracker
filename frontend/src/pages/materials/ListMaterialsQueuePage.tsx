import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap, unwrapEmpty } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { dateInputValue } from "../../utils/dateInputValue";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useUrlState } from "../../hooks/useUrlState";
import { useDebounce } from "../../lib/debounce";
import { MaterialSearchFields } from "../../materials/MaterialSearchFields";
import { MatchedAuthors, MatchedTitle, SimilarTitlesNotice } from "../../materials/SearchMatch";
import { materialKeys, useMaterialAuthors, useMaterialTags } from "../../materials/queries";
import {
  MATERIAL_SEARCH_DEBOUNCE_MS,
  hasMaterialFilters,
  readMaterialSearch,
  toMaterialFilters,
  writeMaterialSearch,
} from "../../materials/search";
import { staggerStyle } from "../../motion/stagger";
import { useCelebration } from "../../motivation/useCelebration";
import type { QueueItem } from "../../api/schema";
import { MaterialCardFooter } from "./card/MaterialCardFooter";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts, type MaterialFact } from "./card/MaterialFacts";
import { linkFacts } from "./card/MaterialLink";
import { MaterialTags } from "./card/MaterialTags";

type Forecast = Pick<
  QueueItem,
  "material_type" | "expected_mean" | "expected_duration" | "expected_completion_date"
>;

const UNKNOWN = "n/a";

function forecastFacts(material: Forecast): MaterialFact[] {
  const unit = itemsLabelLower(material.material_type);
  let mean = UNKNOWN;
  if (material.expected_mean != null) {
    mean = `${Math.ceil(material.expected_mean)} ${unit} per day`;
  }
  let duration = UNKNOWN;
  if (material.expected_duration != null) {
    duration = `${material.expected_duration} days`;
  }
  return [
    { label: "Mean", value: mean },
    { label: "Duration", value: duration },
    { label: "Completion", value: material.expected_completion_date ?? UNKNOWN },
  ];
}

export function ListMaterialsQueuePage() {
  const [startId, setStartId] = useState<string | null>(null);
  const [dateStr, setDateStr] = useState("");
  const qc = useQueryClient();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const navigate = useNavigate();
  const location = useLocation();
  const { triggers } = useContextMenu();
  const [searchParams, setSearchParams] = useSearchParams();
  const [formState, setFormState] = useUrlState(searchParams, readMaterialSearch);

  const debouncedForm = useDebounce(formState, MATERIAL_SEARCH_DEBOUNCE_MS);
  const filters = useMemo(() => toMaterialFilters(debouncedForm), [debouncedForm]);
  const isSearched = hasMaterialFilters(filters);

  const pagination = useCursorPagination(PAGE_SIZE, JSON.stringify(filters), "desc");
  const nextToken = pagination.cursor;

  const q = useQuery({
    queryKey: materialKeys.queueList(filters, nextToken, pagination.order),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/queue", {
          params: {
            query: {
              ...filters,
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order: pagination.order,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const materialTagsQ = useMaterialTags();
  const materialAuthorsQ = useMaterialAuthors();

  const celebrate = useCelebration();
  const startMut = useMutation({
    mutationFn: (p: { materialId: string; startedAt: string }) =>
      unwrapEmpty(
        api.POST("/api/v1/materials/{material_id}/start", {
          params: { path: { material_id: p.materialId } },
          body: { started_at: p.startedAt },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: materialKeys.all });
      void celebrate("start");
    },
  });

  const setToday = () => {
    setDateStr(dateInputValue());
  };

  const openStart = (materialId: string) => {
    setStartId(materialId);
    setToday();
    startMut.reset();
    dialogRef.current?.showModal();
  };

  const materialMenuItems = useCallback(
    (materialId: string): MenuItem[] => [
      {
        label: "Edit",
        action: () => {
          navigate(`/materials/update?material_id=${materialId}`, {
            state: { from: location.pathname + location.search },
          });
        },
      },
    ],
    [navigate, location.pathname, location.search],
  );

  if (q.isLoading) {
    return <p>Loading…</p>;
  }

  const searchForm = (
    <div className="form">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setSearchParams(writeMaterialSearch(formState));
        }}
      >
        <MaterialSearchFields
          value={formState}
          onChange={setFormState}
          tags={materialTagsQ.data?.tags ?? []}
          authors={materialAuthorsQ.data?.authors ?? []}
          suggestionsError={materialTagsQ.error ?? materialAuthorsQ.error}
        />
        <button type="submit" className="submit-button">
          Search
        </button>
      </form>
    </div>
  );

  const data = q.data;
  const hasMaterials = Boolean(data?.items.length);
  const isQueueEmpty = !q.error && !hasMaterials && !isSearched && !q.isPlaceholderData;
  if (isQueueEmpty) {
    return (
      <NotFoundMaterials
        kind="materials"
        action={{ text: "Add a material", to: "/materials/add" }}
      />
    );
  }

  const renderQueue = () => {
    if (q.error) {
      return <PageLoadError pagination={pagination} error={q.error} />;
    }
    if (!data?.items.length) {
      return <NotFoundMaterials kind="materials" />;
    }
    const match = { ...filters, title_match: data.title_match };
    return (
      <>
        <SimilarTitlesNotice match={match} />
        <PageNav pagination={pagination} nextToken={data.next_token} isBusy={q.isPlaceholderData} />
        {data.items.map((material, i) => (
          <div
            key={material.material_id}
            className="material material-card hover queue-item motion-rise-in"
            style={staggerStyle(i)}
            id={material.material_id}
            {...triggers(() => materialMenuItems(material.material_id))}
          >
            <ActionsButton getItems={() => materialMenuItems(material.material_id)} />
            <MaterialCardHeader
              type={material.material_type}
              title={<MatchedTitle text={material.title} match={match} />}
              authors={<MatchedAuthors text={material.authors} match={match} />}
              position={{ index: pagination.offset + i + 1, total: data.total_count }}
            />
            <MaterialFacts
              facts={[
                { label: itemsLabel(material.material_type), value: material.pages },
                ...linkFacts(material.link),
              ]}
            />
            <MaterialTags tags={material.tags} />
            <MaterialFacts title="Forecast" facts={forecastFacts(material)} />
            <MaterialCardFooter>
              <button
                type="button"
                className="submit-button"
                onClick={() => {
                  openStart(material.material_id);
                }}
              >
                Start
              </button>
            </MaterialCardFooter>
          </div>
        ))}
        <PageNav pagination={pagination} nextToken={data.next_token} isBusy={q.isPlaceholderData} />
        <dialog
          ref={dialogRef}
          id="start-material-dialog"
          className="complete-material-dialog"
          onClose={() => {
            setStartId(null);
          }}
        >
          <p className="complete-material-dialog__title">Start date</p>
          <p>
            <label className="complete-material-dialog__label">
              Date{" "}
              <input
                type="date"
                id="start-material-date"
                className="complete-material-dialog__date"
                required
                value={dateStr}
                onChange={(e) => {
                  setDateStr(e.target.value);
                }}
              />
            </label>
          </p>
          {startMut.error ? (
            <p className="error" role="alert">
              {errorMessage(startMut.error)}
            </p>
          ) : null}
          <div className="complete-material-dialog__actions">
            <button
              type="button"
              id="start-material-cancel"
              className="submit-button"
              onClick={() => {
                dialogRef.current?.close();
              }}
            >
              Cancel
            </button>
            <button
              type="button"
              id="start-material-confirm"
              className="submit-button"
              disabled={startMut.isPending}
              onClick={() => {
                if (!startId || !dateStr) {
                  return;
                }
                startMut.mutate(
                  { materialId: startId, startedAt: dateStr },
                  {
                    onSuccess: () => {
                      dialogRef.current?.close();
                      navigate("/materials/reading#header");
                    },
                  },
                );
              }}
            >
              Start
            </button>
          </div>
        </dialog>
        <ScrollArrows />
      </>
    );
  };

  return (
    <>
      {searchForm}
      {renderQueue()}
    </>
  );
}
