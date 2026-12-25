import { useCallback, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import type { ReadingProgressItem, RereadingItem } from "../../api/schema";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { PageLoadError } from "../../components/PageLoadError";
import { PageNav } from "../../components/PageNav";
import { ScrollArrows } from "../../components/ScrollArrows";
import type { MenuItem } from "../../contexts/ContextMenuContext";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { PAGE_SIZE } from "../../api/client";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { useCompleteReread, useRereadingMaterials } from "../../materials/queries";
import { dateInputValue } from "../../utils/dateInputValue";
import { formatDate } from "../../utils/formatDate";
import { DateDialog } from "./DateDialog";
import { ReadingProgress } from "./ReadingProgress";
import { MaterialCard, materialTitleId } from "./card/MaterialCard";
import { MaterialCardFooter } from "./card/MaterialCardFooter";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";

/** The reread in the shape of a reading progress; how many days are left is not known for it. */
function rereadProgress(material: RereadingItem): ReadingProgressItem {
  return {
    material_id: material.material_id,
    percent_completed: material.percent_read,
    remaining_pages: material.pages - material.pages_read,
    remaining_days: null,
  };
}

export function ListRereadingMaterialsPage() {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [completeId, setCompleteId] = useState<string | null>(null);
  const [dateStr, setDateStr] = useState("");
  const navigate = useNavigate();
  const location = useLocation();
  const pagination = useCursorPagination(PAGE_SIZE, "", "desc");

  const q = useRereadingMaterials(pagination.cursor, pagination.order);
  const completeMut = useCompleteReread();

  const materialMenuItems = useCallback(
    (materialId: string): MenuItem[] => [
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

  const openComplete = (materialId: string) => {
    setCompleteId(materialId);
    setDateStr(dateInputValue());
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
        kind="rereading materials"
        action={{ text: "Pick a completed one to go through again", to: "/materials/completed" }}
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
      {items.map((material, idx) => {
        const unit = itemsLabel(material.material_type);
        return (
          <MaterialCard
            key={material.reread_id}
            materialId={material.material_id}
            className="rereading"
            staggerIndex={idx}
            getMenuItems={() => materialMenuItems(material.material_id)}
          >
            <MaterialCardHeader
              type={material.material_type}
              title={material.title}
              titleId={materialTitleId(material.material_id)}
              authors={material.authors}
              position={{
                index: pagination.offset + idx + 1,
                total: q.data?.total_count ?? 0,
              }}
            />
            <ReadingProgress
              title={material.title}
              unit={itemsLabelLower(material.material_type)}
              progress={rereadProgress(material)}
            />
            <MaterialFacts
              facts={[
                { label: unit, value: material.pages },
                { label: "Started", value: formatDate(material.started_at, "UTC") },
                {
                  label: `${unit} completed`,
                  value: `${material.pages_read} of ${material.pages} · ${material.percent_read}%`,
                },
              ]}
            />
            <MaterialCardFooter>
              <button
                type="button"
                className="submit-button"
                aria-describedby={materialTitleId(material.material_id)}
                onClick={() => {
                  openComplete(material.material_id);
                }}
              >
                Complete
              </button>
            </MaterialCardFooter>
          </MaterialCard>
        );
      })}
      <PageNav
        pagination={pagination}
        nextToken={q.data?.next_token}
        isBusy={q.isPlaceholderData}
      />

      <DateDialog
        ref={dialogRef}
        idPrefix="complete-reread"
        title="Reread completion date"
        confirmLabel="Complete"
        date={dateStr}
        onDateChange={setDateStr}
        error={completeMut.error}
        isPending={completeMut.isPending}
        onClose={() => {
          setCompleteId(null);
        }}
        onConfirm={() => {
          if (!completeId || !dateStr) {
            return;
          }
          completeMut.mutate(
            { materialId: completeId, completedAt: dateStr },
            {
              onSuccess: () => {
                dialogRef.current?.close();
              },
            },
          );
        }}
      >
        <p>A reread without reading log records is removed instead.</p>
      </DateDialog>
      <ScrollArrows />
    </>
  );
}
