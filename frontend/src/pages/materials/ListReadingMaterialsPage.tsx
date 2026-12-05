import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap, unwrapEmpty } from "../../api/client";
import { CelebrateButton } from "../../components/CelebrateButton";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { dateInputValue } from "../../utils/dateInputValue";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { materialKeys } from "../../materials/queries";

export function ListReadingMaterialsPage() {
  const qc = useQueryClient();
  const { triggers } = useContextMenu();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [completeId, setCompleteId] = useState<string | null>(null);
  const [dateStr, setDateStr] = useState("");
  const [withOutline, setWithOutline] = useState(false);
  const navigate = useNavigate();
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

  const completeMut = useMutation({
    mutationFn: (p: { materialId: string; completedAt: string; isOutlined: boolean }) =>
      unwrapEmpty(
        api.POST("/api/v1/materials/{material_id}/complete", {
          params: { path: { material_id: p.materialId } },
          body: { completed_at: p.completedAt, is_outlined: p.isOutlined },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: materialKeys.all });
    },
  });

  const materialMenuItems = useCallback(
    (materialId: string): MenuItem[] => [
        {
          label: "Edit",
          action: async () => {
            navigate(`/materials/update?material_id=${materialId}`, {
              state: { from: location.pathname + location.search },
            })
          },
        },
        {
          label: "Open notes",
          action: async () => {
            navigate(`/notes?material_id=${materialId}`);
          },
        },
        {
          label: "Open reading log",
          action: async () => {
            navigate(`/reading_logs?material_id=${materialId}#header`);
          },
        },
        {
          label: "Add note",
          action: async () => {
            navigate(`/notes/add?material_id=${materialId}`);
          },
        },
        {
          label: "Add reading log",
          action: async () => {
            navigate(`/reading_logs/add?material_id=${materialId}#header`, {
              state: { from: location.pathname + location.search },
            });
          },
        },
      ],
    [navigate],
  );

  const setToday = () => {
    setDateStr(dateInputValue());
  };

  const openComplete = (materialId: string) => {
    setCompleteId(materialId);
    setToday();
    setWithOutline(false);
    dialogRef.current?.showModal();
  };

  useEffect(() => {
    const d = dialogRef.current;
    if (!d) {
      return;
    }
    const onClose = () => {
      setCompleteId(null);
    };
    d.addEventListener("close", onClose);
    return () => {
      d.removeEventListener("close", onClose);
    };
  }, []);

  if (q.isLoading) {
    return <p>Loading…</p>;
  }
  if (q.error) {
    return <PageLoadError pagination={pagination} error={q.error} />;
  }
  const stats = q.data?.statistics;
  if (!stats?.length) {
    return <NotFoundMaterials kind="reading materials" />;
  }

  return (
    <>
      <PageNav
        pagination={pagination}
        nextToken={q.data?.next_token}
        isBusy={q.isPlaceholderData}
      />
      {stats.map((ms) => {
        const material = ms.material;
        const il = itemsLabel(material.material_type);
        const ill = itemsLabelLower(material.material_type);
        return (
          <div
            key={material.material_id}
            className="material hover reading"
            id={material.material_id}
            {...triggers(() => materialMenuItems(material.material_id))}
          >
            <ActionsButton getItems={() => materialMenuItems(material.material_id)} />
            <p> Title: «{material.title}» </p>
            <p> Author: {material.authors} </p>
            <p>
              {" "}
              {il}: {material.pages}{" "}
            </p>
            <p> Type: {material.material_type} </p>
            {material.tags.length > 0 ? <p> Tags: {material.tags.join(", ")} </p> : null}
            {material.link ? <p> Link: {material.link} </p> : null}
            <hr title="Analytics" />
            <p> Started at: {ms.started_at} </p>
            <p> Is being reading: {ms.duration} days </p>
            <p> Total duration: {ms.total_reading_duration} </p>
            <p>
              {" "}
              Total {ill} completed: {ms.total}, {ms.percent_completed}%{" "}
            </p>
            <p> Notes count: {ms.notes_count} notes </p>
            <p>
              {" "}
              Mean: {ms.mean} {ill} per day{" "}
            </p>
            <p> Lost time: {ms.lost_time} days </p>
            <hr title="Remains" />
            <p>
              {" "}
              Remaining {ill}: {ms.remaining_pages}{" "}
            </p>
            <p> Remaining days: {ms.remaining_days} </p>
            <p> Would be completed: {ms.would_be_completed} </p>
            {ms.max_record && ms.min_record ? (
              <>
                <hr title="Min/max" />
                <p>
                  {" "}
                  Max: {ms.max_record.count} {ill}, {ms.max_record.date}{" "}
                </p>
                <p>
                  {" "}
                  Min: {ms.min_record.count} {ill}, {ms.min_record.date}{" "}
                </p>
              </>
            ) : null}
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
          <CelebrateButton
            id="complete-material-confirm"
            className="submit-button"
            onClick={async () => {
              if (!completeId || !dateStr) {
                return;
              }
              try {
                await completeMut.mutateAsync({
                  materialId: completeId,
                  completedAt: dateStr,
                  isOutlined: withOutline,
                });
                dialogRef.current?.close();
                navigate(`/materials/completed/${completeId}`);
              } catch (err) {
                window.alert(errorMessage(err));
              }
            }}
          >
            Complete
          </CelebrateButton>
        </div>
      </dialog>
      <ScrollArrows />
    </>
  );
}
