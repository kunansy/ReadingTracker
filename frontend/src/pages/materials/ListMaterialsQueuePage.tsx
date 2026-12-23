import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { api, PAGE_SIZE, unwrap, unwrapEmpty } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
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
import { useCelebration } from "../../motivation/useCelebration";
import type { QueueItem } from "../../api/schema";
import { DateDialog } from "./DateDialog";
import { MaterialCard } from "./card/MaterialCard";
import { MaterialCardFooter } from "./card/MaterialCardFooter";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts, type MaterialFact } from "./card/MaterialFacts";
import { linkFacts } from "./card/MaterialLink";
import { MaterialTags } from "./card/MaterialTags";
import { useEditMenuItem } from "./card/useEditMenuItem";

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
  const editMenuItem = useEditMenuItem();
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
          <MaterialCard
            key={material.material_id}
            materialId={material.material_id}
            className="queue-item"
            staggerIndex={i}
            getMenuItems={() => [editMenuItem(material.material_id)]}
          >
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
          </MaterialCard>
        ))}
        <PageNav pagination={pagination} nextToken={data.next_token} isBusy={q.isPlaceholderData} />
        <DateDialog
          ref={dialogRef}
          idPrefix="start-material"
          title="Start date"
          confirmLabel="Start"
          date={dateStr}
          onDateChange={setDateStr}
          error={startMut.error}
          isPending={startMut.isPending}
          onCancel={() => {
            dialogRef.current?.close();
          }}
          onClose={() => {
            setStartId(null);
          }}
          onConfirm={() => {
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
        />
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
