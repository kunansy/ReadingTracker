import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrapEmpty } from "../../api/client";
import type { ReadingProgressItem } from "../../api/schema";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { QueryStateFromResult } from "../../components/QueryState";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { formatDate } from "../../utils/formatDate";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import {
  materialKeys,
  readingListOptions,
  useMaterialAnalytics,
  useReadingProgress,
} from "../../materials/queries";
import { useCelebration } from "../../motivation/useCelebration";
import { completeAction } from "../../motivation/describeEffect";
import { DateDialog } from "./DateDialog";
import { MaterialAnalytics } from "./MaterialAnalytics";
import { ReadingProgress, type ReadingProgressValue } from "./ReadingProgress";
import { MaterialCard, materialTitleId } from "./card/MaterialCard";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";
import { linkFacts } from "./card/MaterialLink";
import { MaterialTags } from "./card/MaterialTags";
import { useReadingMenuItems } from "./card/useReadingMenuItems";
import { useDateDialog } from "./useDateDialog";

import "../../styles/materials/card.css";

interface CompleteRequest {
  materialId: string;
  completedAt: string;
  isOutlined: boolean;
  notesCount: number;
}

function progressValue(item: ReadingProgressItem | undefined): ReadingProgressValue | undefined {
  if (!item) {
    return undefined;
  }
  return {
    percent: item.percent_completed,
    remainingPages: item.remaining_pages,
    remainingDays: item.remaining_days,
  };
}

export function ListReadingMaterialsPage() {
  const qc = useQueryClient();
  const {
    ref: dialogRef,
    target: completeId,
    date: dateStr,
    setDate: setDateStr,
    open: openDialog,
    close: closeDialog,
    clearTarget,
  } = useDateDialog<string>();
  const [withOutline, setWithOutline] = useState(false);
  const navigate = useNavigate();
  const materialMenuItems = useReadingMenuItems();
  const pagination = useCursorPagination(PAGE_SIZE, "", "desc");

  const q = useQuery({
    ...readingListOptions(pagination.cursor, pagination.order),
    placeholderData: keepPreviousData,
  });

  // The list never waits for the progress: it fills its place in the cards when it arrives.
  const progressQ = useReadingProgress();
  const completingQ = useMaterialAnalytics(completeId);

  const celebrate = useCelebration();
  const completeMut = useMutation({
    mutationFn: (p: CompleteRequest) =>
      unwrapEmpty(
        api.POST("/api/v1/materials/{material_id}/complete", {
          params: { path: { material_id: p.materialId } },
          body: { completed_at: p.completedAt, is_outlined: p.isOutlined },
        }),
      ),
    onSuccess: (_, { notesCount, isOutlined }) => {
      void qc.invalidateQueries({ queryKey: materialKeys.all });
      void celebrate(completeAction(notesCount, isOutlined));
    },
  });

  const openComplete = (materialId: string) => {
    setWithOutline(false);
    completeMut.reset();
    openDialog(materialId);
  };

  return (
    <QueryStateFromResult
      query={q}
      errorRenderer={(err) => <PageLoadError pagination={pagination} error={err} />}
    >
      {(data) => {
        const items = data.items;
        if (!items.length) {
          return (
            <>
              {pagination.hasPrev ? <PageNav pagination={pagination} nextToken={null} /> : null}
              <NotFoundMaterials
                kind="reading materials"
                action={{ text: "Pick the next one from the queue", to: "/materials/queue" }}
              />
            </>
          );
        }

        return (
          <>
            <PageNav
              pagination={pagination}
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />
            {progressQ.error ? (
              <p className="error" role="alert">
                Could not load the progress: {errorMessage(progressQ.error)}
              </p>
            ) : null}
            {items.map((material, idx) => (
              <MaterialCard
                key={material.material_id}
                materialId={material.material_id}
                className="reading"
                staggerIndex={idx}
                getMenuItems={() => materialMenuItems(material.material_id)}
              >
                <MaterialCardHeader
                  type={material.material_type}
                  title={material.title}
                  titleId={materialTitleId(material.material_id)}
                  authors={material.authors}
                />
                <ReadingProgress
                  title={material.title}
                  unit={itemsLabelLower(material.material_type)}
                  progress={progressValue(progressQ.data?.get(material.material_id))}
                />
                <MaterialFacts
                  facts={[
                    { label: itemsLabel(material.material_type), value: material.pages },
                    { label: "Started", value: formatDate(material.started_at, "UTC") },
                    ...linkFacts(material.link),
                  ]}
                />
                <MaterialTags tags={material.tags} />
                <MaterialAnalytics
                  materialId={material.material_id}
                  describedBy={materialTitleId(material.material_id)}
                >
                  <button
                    type="button"
                    className="submit-button"
                    onClick={() => {
                      openComplete(material.material_id);
                    }}
                  >
                    Complete
                  </button>
                </MaterialAnalytics>
              </MaterialCard>
            ))}
            <PageNav
              pagination={pagination}
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />

            <DateDialog
              ref={dialogRef}
              idPrefix="complete-material"
              title="Completion date"
              confirmLabel="Complete"
              date={dateStr}
              onDateChange={setDateStr}
              error={completeMut.error}
              isPending={completeMut.isPending}
              onClose={clearTarget}
              onConfirm={() => {
                if (!completeId || !dateStr) {
                  return;
                }
                completeMut.mutate(
                  {
                    materialId: completeId,
                    completedAt: dateStr,
                    isOutlined: withOutline,
                    notesCount: completingQ.data?.statistics.notes_count ?? 0,
                  },
                  {
                    onSuccess: () => {
                      closeDialog();
                      navigate(`/materials/completed/${completeId}`);
                    },
                  },
                );
              }}
            >
              <p>
                <label className="complete-material-dialog__checkbox">
                  <input
                    type="checkbox"
                    id="complete-material-outlined"
                    checked={withOutline}
                    onChange={(e) => {
                      setWithOutline(e.target.checked);
                    }}
                  />
                  With outline
                </label>
              </p>
            </DateDialog>
            <ScrollArrows />
          </>
        );
      }}
    </QueryStateFromResult>
  );
}
