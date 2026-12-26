import { useEffect, useRef } from "react";

import type { NoteActions } from "./useNoteActions";

type NoteActionErrorProps = Pick<NoteActions, "error" | "dismissError">;

/** Why a note was not deleted or restored; nothing when no action failed. */
export function NoteActionError({ error, dismissError }: NoteActionErrorProps) {
  const ref = useRef<HTMLParagraphElement>(null);

  // The menu also opens far below the message: at the end of a long note or of the list.
  useEffect(() => {
    if (error) {
      ref.current?.scrollIntoView({ block: "center" });
    }
  }, [error]);

  if (!error) {
    return null;
  }
  return (
    <p ref={ref} className="error" role="alert">
      {error}{" "}
      <button type="button" aria-label="Dismiss error" onClick={dismissError}>
        ×
      </button>
    </p>
  );
}
