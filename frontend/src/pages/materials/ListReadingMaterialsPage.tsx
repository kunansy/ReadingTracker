import {
  hashKey,
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap, unwrapEmpty } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { dateInputValue } from "../../utils/dateInputValue";
import { formatDate } from "../../utils/formatDate";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { materialKeys, useReadingAnalytics, useReadingProgress } from "../../materials/queries";
import { staggerStyle } from "../../motion/stagger";
import { useCelebration } from "../../motivation/useCelebration";
import { completeAction } from "../../motivation/describeEffect";
import { ReadingAnalytics } from "./ReadingAnalytics";
import { ReadingProgress } from "./ReadingProgress";

interface CompleteRequest {
  materialId: string;
  completedAt: string;
  isOutlined: boolean;
  notesCount: number;
}

export function ListReadingMaterialsPage() {
  const qc = useQueryClient();
  const { triggers } = useContextMenu();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [completeId, setCompleteId] = useState<string | null>(null);
  const [dateStr, setDateStr] = useState("");
  const [withOutline, setWithOutline] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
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
  const completingQ = useReadingAnalytics(completeId);

  const celebrate = useCelebration();
  const completeMut = useMutation({
    mutationFn: (p: CompleteRequest) =>
      unwrapEmpty(
        api.POST("/api/v1/materials/{material_id}/complete", {
          params: { path: { material_id: p.materialId } },
          body: { completed_at: p.completedAt, is_outlined: p.isOutlined },
        }),
      ),
    onSuccess: (_, { materialId, notesCount, isOutlined }) => {
      // The material is not being read any more: its analytics would answer 404.
      const goneKey = hashKey(materialKeys.readingAnalytics(materialId));
      void qc.invalidateQueries({
        queryKey: materialKeys.all,
        predicate: ({ queryKey }) => hashKey(queryKey) !== goneKey,
      });
      void celebrate(completeAction(notesCount, isOutlined));
    },
  });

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
    [navigate, location.pathname, location.search],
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
      {items.map((material, idx) => {
        const il = itemsLabel(material.material_type);
        const ill = itemsLabelLower(material.material_type);
        return (
          <div
            key={material.material_id}
            className="material hover reading motion-rise-in"
            style={staggerStyle(idx)}
            id={material.material_id}
            {...triggers(() => materialMenuItems(material.material_id))}
          >
            <ActionsButton getItems={() => materialMenuItems(material.material_id)} />
            <p> Title: «{material.title}» </p>
            {progressQ.error && !progressQ.data ? null : (
              <ReadingProgress
                title={material.title}
                unit={ill}
                progress={progressQ.data?.get(material.material_id)}
              />
            )}
            <p> Author: {material.authors} </p>
            <p>
              {" "}
              {il}: {material.pages}{" "}
            </p>
            <p> Type: {material.material_type} </p>
            {material.tags.length > 0 ? <p> Tags: {material.tags.join(", ")} </p> : null}
            {material.link ? <p> Link: {material.link} </p> : null}
            {material.started_at ? (
              <p> Started at: {formatDate(material.started_at, "UTC")} </p>
            ) : null}
            <ReadingAnalytics materialId={material.material_id} />
            <div
              className="complete form"
              title={`Complete the material id=${material.material_id}`}
            >
              <button
                type="button"
                className="submit-button complete-material-open"
                onClick={() => {
                  openComplete(material.material_id);
                }}
              >
                Complete
              </button>
            </div>
          </div>
        );
      })}
      <PageNav
        pagination={pagination}
        nextToken={q.data?.next_token}
        isBusy={q.isPlaceholderData}
      />

      <dialog
        ref={dialogRef}
        id="complete-material-dialog"
        className="complete-material-dialog"
        onClose={() => {
          setCompleteId(null);
        }}
      >
        <p className="complete-material-dialog__title">Completion date</p>
        <p>
          <label className="complete-material-dialog__label">
            Date{" "}
            <input
              type="date"
              id="complete-material-date"
              className="complete-material-dialog__date"
              required
              value={dateStr}
              onChange={(e) => {
                setDateStr(e.target.value);
              }}
            />
          </label>
        </p>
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
        {completeMut.error ? (
          <p className="error" role="alert">
            {errorMessage(completeMut.error)}
          </p>
        ) : null}
        <div className="complete-material-dialog__actions">
          <button
            type="button"
            id="complete-material-cancel"
            className="submit-button"
            onClick={() => {
              dialogRef.current?.close();
            }}
          >
            Cancel
          </button>
          <button
            type="button"
            id="complete-material-confirm"
            className="submit-button"
            disabled={completeMut.isPending}
            onClick={() => {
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
            Complete
          </button>
        </div>
      </dialog>
      <ScrollArrows />
    </>
  );
}
