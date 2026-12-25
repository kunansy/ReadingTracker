import { useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import type { CompletedItem } from "../../api/schema";
import { rereadActionLabel } from "../../materials/format";
import { useRereadingMaterialTitles, useStartReread } from "../../materials/queries";
import { REREADING_HEADER_PATH } from "../../materials/routes";
import { dateInputValue } from "../../utils/dateInputValue";
import { DateDialog } from "./DateDialog";

interface RereadDialog {
  /** Whether the material has an open reread; `undefined` until the server has said so. */
  isRereading: (materialId: string) => boolean | undefined;
  /** Why it is not known which materials have an open reread; `null` while the titles are cached. */
  titlesError: Error | null;
  /** Asks for the start date of the reread; `opener` gets the focus back when the dialog closes. */
  open: (material: CompletedItem, opener: HTMLElement | null) => void;
  /** The dialog itself: render it once on the page. */
  dialog: ReactNode;
}

/** One start-date dialog for every completed material of a page. */
export function useRereadDialog(): RereadDialog {
  const navigate = useNavigate();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLElement>(null);
  const [target, setTarget] = useState<CompletedItem | null>(null);
  const [date, setDate] = useState("");
  const rereadMut = useStartReread();
  const titlesQ = useRereadingMaterialTitles();
  const rereadingTitles = titlesQ.data?.items;
  const label = target ? rereadActionLabel(target.material_type) : "";

  const isRereading = (materialId: string): boolean | undefined => {
    if (rereadingTitles === undefined) {
      return undefined;
    }
    return materialId in rereadingTitles;
  };

  const open = (material: CompletedItem, opener: HTMLElement | null): void => {
    openerRef.current = opener;
    setTarget(material);
    setDate(dateInputValue());
    rereadMut.reset();
    dialogRef.current?.showModal();
  };

  const dialog = (
    <DateDialog
      ref={dialogRef}
      idPrefix="reread"
      title={`${label}: start date`}
      confirmLabel={label}
      date={date}
      onDateChange={setDate}
      error={rereadMut.error}
      isPending={rereadMut.isPending}
      onClose={() => {
        // The dialog opens from a menu item that is gone by now, so it has nothing to return to.
        openerRef.current?.focus({ preventScroll: true });
      }}
      onConfirm={() => {
        if (!target || !date) {
          return;
        }
        rereadMut.mutate(
          { materialId: target.material_id, startedAt: date },
          {
            onSuccess: () => {
              dialogRef.current?.close();
              navigate(REREADING_HEADER_PATH);
            },
          },
        );
      }}
    />
  );

  const titlesError = rereadingTitles === undefined ? titlesQ.error : null;

  return { isRereading, titlesError, open, dialog };
}
