import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap, unwrapEmpty } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import type { MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { dateInputValue } from "../../utils/dateInputValue";
import { formatDate } from "../../utils/formatDate";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { materialKeys, useMaterialAnalytics, useReadingProgress } from "../../materials/queries";
import { useCelebration } from "../../motivation/useCelebration";
import { completeAction } from "../../motivation/describeEffect";
import { DateDialog } from "./DateDialog";
import { MaterialAnalytics } from "./MaterialAnalytics";
import { ReadingProgress } from "./ReadingProgress";
import { MaterialCard, materialTitleId } from "./card/MaterialCard";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";
import { linkFacts } from "./card/MaterialLink";
import { MaterialTags } from "./card/MaterialTags";
import { useEditMenuItem } from "./card/useEditMenuItem";

interface CompleteRequest {
  materialId: string;
  completedAt: string;
  isOutlined: boolean;
  notesCount: number;
}

export function ListReadingMaterialsPage() {
  const qc = useQueryClient();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [completeId, setCompleteId] = useState<string | null>(null);
  const [dateStr, setDateStr] = useState("");
  const [withOutline, setWithOutline] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const editMenuItem = useEditMenuItem();
  const pagination = useCursorPagination(PAGE_SIZE, "", "desc");
  const nextToken = pagination.cursor;

  const q = useQuery({
    queryKey: materialKeys.readingList(nextToken, pagination.order),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/reading", {
          params: {
            query: {
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order: pagination.order,
            },
          },
        }),
      ),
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

  const materialMenuItems = useCallback(
    (materialId: string): MenuItem[] => [
      editMenuItem(materialId),
      {
        label: "Open notes",
        action: () => {
          navigate(`/notes?material_id=${materialId}`);
        },
      },
      {
        label: "Open reading log",
        action: () => {
          navigate(`/reading_logs?material_id=${materialId}#header`);
        },
      },
      {
        label: "Add note",
        action: () => {
          navigate(`/notes/add?material_id=${materialId}`);
        },
      },
      {
        label: "Add reading log",
        action: () => {
          navigate(`/reading_logs/add?material_id=${materialId}#header`, {
            state: { from: location.pathname + location.search },
          });
        },
      },
    ],
    [editMenuItem, navigate, location.pathname, location.search],
  );

  const setToday = () => {
    setDateStr(dateInputValue());
  };

  const openComplete = (materialId: string) => {
    setCompleteId(materialId);
    setToday();
    setWithOutline(false);
    completeMut.reset();
    dialogRef.current?.showModal();
  };

  if (q.isLoading) {
    return <p>Loading…</p>;
  }
  if (q.error) {
    return <PageLoadError pagination={pagination} error={q.error} />;
  }
  const items = q.data?.items;
  if (!items?.length) {
    return (
      <NotFoundMaterials
        kind="reading materials"
        action={{ text: "Pick the next one from the queue", to: "/materials/queue" }}
      />
    );
  }

  return (
    <>
      <PageNav
        pagination={pagination}
        nextToken={q.data?.next_token}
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
            progress={progressQ.data?.get(material.material_id)}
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
        nextToken={q.data?.next_token}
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
        onCancel={() => {
          dialogRef.current?.close();
        }}
        onClose={() => {
          setCompleteId(null);
        }}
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
                dialogRef.current?.close();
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
}
