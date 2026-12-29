import type { RereadingItem } from "../../api/schema";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { PageLoadError } from "../../components/PageLoadError";
import { PageNav } from "../../components/PageNav";
import { QueryStateFromResult } from "../../components/QueryState";
import { ScrollArrows } from "../../components/ScrollArrows";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { PAGE_SIZE } from "../../api/client";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import { useCompleteReread, useRereadingMaterials } from "../../materials/queries";
import { focusMain } from "../../utils/focusMain";
import { formatDate } from "../../utils/formatDate";
import { DateDialog } from "./DateDialog";
import { ReadingProgress, type ReadingProgressValue } from "./ReadingProgress";
import { MaterialCard, materialTitleId } from "./card/MaterialCard";
import { MaterialCardFooter } from "./card/MaterialCardFooter";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";
import { useReadingMenuItems } from "./card/useReadingMenuItems";
import { useDateDialog } from "./useDateDialog";

import "../../styles/materials/card.css";

interface EndingTexts {
  action: string;
  title: string;
  dismiss: string | undefined;
  note: string | null;
}

const COMPLETE_TEXTS: EndingTexts = {
  action: "Complete",
  title: "Reread completion date",
  dismiss: undefined,
  note: null,
};

const CANCEL_TEXTS: EndingTexts = {
  action: "Cancel reread",
  title: "Cancel the reread",
  dismiss: "Keep the reread",
  note: "The reread has no reading log records: it is removed.",
};

/**
 * How a reread can be ended now, if at all. The server removes a reread without records
 * and completes only the one that is read exactly to the end.
 */
function endingTexts(material: RereadingItem): EndingTexts | null {
  if (material.pages_read === 0) {
    return CANCEL_TEXTS;
  }
  if (material.pages_read === material.pages) {
    return COMPLETE_TEXTS;
  }
  return null;
}

/** How many days are left is not known for a reread. */
function rereadProgress(material: RereadingItem): ReadingProgressValue {
  return {
    percent: material.percent_read,
    // The pages of a material may be cut below what is already reread.
    remainingPages: Math.max(0, material.pages - material.pages_read),
    remainingDays: null,
  };
}

export function ListRereadingMaterialsPage() {
  const {
    ref: dialogRef,
    target: ending,
    date: dateStr,
    setDate: setDateStr,
    open: openDialog,
    close: closeDialog,
    clearTarget,
  } = useDateDialog<RereadingItem>();
  const dialogTexts = (ending && endingTexts(ending)) ?? COMPLETE_TEXTS;
  const materialMenuItems = useReadingMenuItems();
  const pagination = useCursorPagination(PAGE_SIZE, "", "desc");

  const q = useRereadingMaterials(pagination.cursor, pagination.order);
  const completeMut = useCompleteReread();

  const openEnding = (material: RereadingItem) => {
    completeMut.reset();
    openDialog(material);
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
                kind="rereading materials"
                action={{
                  text: "Pick a completed one to go through again",
                  to: "/materials/completed",
                }}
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
            {items.map((material, idx) => {
              const unit = itemsLabel(material.material_type);
              const texts = endingTexts(material);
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
                      total: data.total_count,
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
                      { label: `${unit} completed`, value: material.pages_read },
                    ]}
                  />
                  {texts ? (
                    <MaterialCardFooter>
                      <button
                        type="button"
                        className="submit-button"
                        aria-describedby={materialTitleId(material.material_id)}
                        onClick={() => {
                          openEnding(material);
                        }}
                      >
                        {texts.action}
                      </button>
                    </MaterialCardFooter>
                  ) : null}
                </MaterialCard>
              );
            })}
            <PageNav
              pagination={pagination}
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />

            <DateDialog
              ref={dialogRef}
              idPrefix="complete-reread"
              title={dialogTexts.title}
              confirmLabel={dialogTexts.action}
              dismissLabel={dialogTexts.dismiss}
              date={dateStr}
              onDateChange={setDateStr}
              error={completeMut.error}
              isPending={completeMut.isPending}
              onClose={clearTarget}
              onConfirm={() => {
                if (!ending || !dateStr) {
                  return;
                }
                completeMut.mutate(
                  { materialId: ending.material_id, completedAt: dateStr },
                  {
                    onSuccess: () => {
                      closeDialog();
                      // The card of the reread leaves the list with the button that was focused.
                      focusMain();
                    },
                  },
                );
              }}
            >
              {ending ? <p>{ending.title}</p> : null}
              {dialogTexts.note ? <p>{dialogTexts.note}</p> : null}
            </DateDialog>
            <ScrollArrows />
          </>
        );
      }}
    </QueryStateFromResult>
  );
}
