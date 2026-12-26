import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, errorMessage, unwrapEmpty } from "../../api/client";
import { materialKeys } from "../../materials/queries";
import { needsLiveNote, noteKeys } from "../../notes/queries";

export interface NoteActions {
  deleteNote: (noteId: string) => void;
  restoreNote: (noteId: string) => void;
  error: string | null;
  dismissError: () => void;
}

interface Failure {
  seq: number;
  message: string;
}

export function useNoteActions(): NoteActions {
  const qc = useQueryClient();
  const seq = useRef(0);
  const [failure, setFailure] = useState<Failure | null>(null);

  // A failure stays visible until an action started after it succeeds.
  const common = {
    onMutate: () => ++seq.current,
    onError: (err: unknown, _noteId: string, started: number | undefined) => {
      setFailure({ seq: started ?? seq.current, message: errorMessage(err) });
    },
    onSuccess: (_data: unknown, _noteId: string, started: number) => {
      setFailure((prev) => (prev && prev.seq < started ? null : prev));
    },
  };
  const refreshNotes = () => {
    void qc.invalidateQueries({ queryKey: noteKeys.all });
    void qc.invalidateQueries({ queryKey: materialKeys.analyticsAll });
  };
  /** The queries that need the note alive are left stale: refetched now, they would show a 404. */
  const refreshAfterDelete = (noteId: string) => {
    void qc.invalidateQueries({
      queryKey: noteKeys.all,
      predicate: (query) => needsLiveNote(query.queryKey, noteId),
      refetchType: "none",
    });
    void qc.invalidateQueries({
      queryKey: noteKeys.all,
      predicate: (query) => !needsLiveNote(query.queryKey, noteId),
    });
    void qc.invalidateQueries({ queryKey: materialKeys.analyticsAll });
  };

  const deleteMut = useMutation({
    ...common,
    mutationFn: async (noteId: string) => {
      await unwrapEmpty(
        api.DELETE("/api/v1/notes/{note_id}", { params: { path: { note_id: noteId } } }),
      );
    },
    onSettled: (_data, err, noteId) => {
      if (err) {
        refreshNotes();
        return;
      }
      refreshAfterDelete(noteId);
    },
  });

  const restoreMut = useMutation({
    ...common,
    mutationFn: async (noteId: string) => {
      await unwrapEmpty(
        api.POST("/api/v1/notes/{note_id}/restore", { params: { path: { note_id: noteId } } }),
      );
    },
    onSettled: refreshNotes,
  });

  return {
    deleteNote: deleteMut.mutate,
    restoreNote: restoreMut.mutate,
    error: failure?.message ?? null,
    dismissError: () => {
      setFailure(null);
    },
  };
}
