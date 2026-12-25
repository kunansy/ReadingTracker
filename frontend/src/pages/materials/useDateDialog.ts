import { useRef, useState, type RefObject } from "react";

import { dateInputValue } from "../../utils/dateInputValue";

interface DateDialogState<T> {
  ref: RefObject<HTMLDialogElement | null>;
  /** What the dialog was opened for; kept until `clearTarget`, so that it outlives the closing. */
  target: T | null;
  date: string;
  setDate: (date: string) => void;
  /** Opens the dialog for `target` on today. */
  open: (target: T) => void;
  close: () => void;
  clearTarget: () => void;
}

/** The state of a `DateDialog` that a list shares between its items. */
export function useDateDialog<T>(): DateDialogState<T> {
  const ref = useRef<HTMLDialogElement>(null);
  const [target, setTarget] = useState<T | null>(null);
  const [date, setDate] = useState("");

  return {
    ref,
    target,
    date,
    setDate,
    open: (next: T) => {
      setTarget(next);
      setDate(dateInputValue());
      ref.current?.showModal();
    },
    close: () => {
      ref.current?.close();
    },
    clearTarget: () => {
      setTarget(null);
    },
  };
}
