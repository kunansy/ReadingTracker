import type { ReactNode, Ref } from "react";

import { errorMessage } from "../../api/client";

import "../../styles/materials/date_dialog.css";

interface DateDialogProps {
  ref: Ref<HTMLDialogElement>;
  /** Starts the ids of the dialog and of its controls, e.g. "start-material". */
  idPrefix: string;
  title: string;
  confirmLabel: string;
  /** The button that closes the dialog without the action; "Cancel" unless the action is itself a cancel. */
  dismissLabel?: string | undefined;
  date: string;
  onDateChange: (date: string) => void;
  error: unknown;
  isPending: boolean;
  onConfirm: () => void;
  onClose: () => void;
  /** Fields below the date. */
  children?: ReactNode;
}

/** A modal that asks for the date of a material action before it is confirmed. */
export function DateDialog({
  ref,
  idPrefix,
  title,
  confirmLabel,
  dismissLabel = "Cancel",
  date,
  onDateChange,
  error,
  isPending,
  onConfirm,
  onClose,
  children,
}: DateDialogProps) {
  return (
    <dialog
      ref={ref}
      id={`${idPrefix}-dialog`}
      className="complete-material-dialog"
      aria-labelledby={`${idPrefix}-title`}
      onClose={onClose}
    >
      <p id={`${idPrefix}-title`} className="complete-material-dialog__title">
        {title}
      </p>
      <p>
        <label className="complete-material-dialog__label">
          Date{" "}
          <input
            type="date"
            id={`${idPrefix}-date`}
            className="complete-material-dialog__date"
            required
            value={date}
            onChange={(e) => {
              onDateChange(e.target.value);
            }}
          />
        </label>
      </p>
      {children}
      {error ? (
        <p className="error" role="alert">
          {errorMessage(error)}
        </p>
      ) : null}
      <div className="complete-material-dialog__actions">
        <button
          type="button"
          id={`${idPrefix}-cancel`}
          className="submit-button"
          onClick={(e) => {
            e.currentTarget.closest("dialog")?.close();
          }}
        >
          {dismissLabel}
        </button>
        <button
          type="button"
          id={`${idPrefix}-confirm`}
          className="submit-button"
          disabled={isPending}
          onClick={onConfirm}
        >
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
