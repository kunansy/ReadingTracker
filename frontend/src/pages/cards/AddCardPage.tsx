import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrap } from "../../api/client";
import { cardKeys } from "../../cards/queries";
import { noteKeys, useNotesMeta } from "../../notes/queries";
import type { SearchNotesItem } from "../../api/schema";
import { NoteContent } from "../../components/NoteContent";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { QueryStateFromResult, QueryStateFromResults } from "../../components/QueryState";
import { useResettableState } from "../../hooks/useResettableState";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { isUuid } from "../../utils/isUuid";
import { SpellTextarea } from "../../components/SpellTextarea";
import { noteQuery } from "../../utils/noteText";
import { statePath } from "../../utils/statePath";
import { isInteractiveTarget } from "../../utils/isInteractiveTarget";
import { CARD_TEXT_MAX_LENGTH } from "../../api/constraints";
import { useCelebration } from "../../motivation/useCelebration";

import "../../styles/cards/add_card.css";

const NOTES_PAGE_SIZE = 100;

const NO_NOTES: SearchNotesItem[] = [];

interface NoteOptionProps {
  note: SearchNotesItem;
  hasCard: boolean;
  isChosen: boolean;
  onChoose: (note: SearchNotesItem) => void;
}

function NoteOption({ note, hasCard, isChosen, onChoose }: NoteOptionProps) {
  return (
    // The "Choose" button is the control; a click on the rest of the note is a mouse shortcut for it.
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
    <li
      className={["note", "hover", hasCard ? "with_card" : "without_card"].join(" ")}
      id={`note-${note.note_id}`}
      onClick={(e) => {
        if (!isInteractiveTarget(e.target)) {
          onChoose(note);
        }
      }}
    >
      <NoteContent content={note.content} />
      <p className="note-page">Page: {note.page}</p>
      <p className="note-id">ID: {note.note_id}</p>
      <button
        type="button"
        className="submit-button note-picker__choose"
        aria-pressed={isChosen}
        onClick={() => {
          onChoose(note);
        }}
      >
        {isChosen ? "Chosen" : "Choose"}
      </button>
    </li>
  );
}

export function AddCardPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialMaterialId = searchParams.get("material_id") ?? "";
  const initialNoteId = searchParams.get("note_id") ?? "";

  const [materialId, setMaterialId] = useResettableState(initialMaterialId);
  const [noteId, setNoteId] = useResettableState(initialNoteId);
  const [question, setQuestion] = useState("");
  const [askedNote, setAskedNote] = useState<SearchNotesItem>();
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState<string | null>(null);

  const qc = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const from = statePath(location.state, "/cards");

  const metaQ = useNotesMeta();

  const notesMaterialId = isUuid(materialId) ? materialId : "";
  const notesPagination = useCursorPagination(NOTES_PAGE_SIZE, notesMaterialId, "asc");
  const notesNextToken = notesPagination.cursor;

  const notesQ = useQuery({
    queryKey: noteKeys.search({
      materialId: notesMaterialId,
      nextToken: notesNextToken,
      order: notesPagination.order,
    }),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/search", {
          params: {
            query: {
              material_id: notesMaterialId || null,
              next_token: notesNextToken ?? null,
              page_size: NOTES_PAGE_SIZE,
              order: notesPagination.order,
            },
          },
        }),
      ),
  });

  const notesWithCardsQ = useQuery({
    queryKey: cardKeys.notesWithCards(materialId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/cards/notes-with-cards", {
          params: { query: isUuid(materialId) ? { material_id: materialId } : {} },
        }),
      ),
    staleTime: 30_000,
  });

  const celebrate = useCelebration();
  const addMut = useMutation({
    mutationFn: async () => {
      const mid = materialId.trim();
      const nid = noteId.trim();
      const q = question.trim();
      const a = answer.trim();

      if (!isUuid(mid)) {
        throw new Error("Choose a valid material (UUID)");
      }
      if (!isUuid(nid)) {
        throw new Error("Choose a valid note (UUID)");
      }
      if (!q) {
        throw new Error("Question is required");
      }

      await unwrap(
        api.POST("/api/v1/cards/", {
          body: {
            material_id: mid,
            note_id: nid,
            question: q,
            answer: a || null,
          },
        }),
      );
      return nid;
    },
    onSuccess: (nid) => {
      setError(null);
      setQuestion("");
      void celebrate("card");
      setAnswer("");

      void qc.invalidateQueries({ queryKey: cardKeys.all });
      // Both carry the count of the cards of the note.
      void qc.invalidateQueries({ queryKey: noteKeys.byId(nid) });
      void qc.invalidateQueries({ queryKey: noteKeys.searchAll });
      navigate(from);
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  const materialsTitles = metaQ.data?.titles;
  const materialTitle = materialsTitles?.byId[materialId];
  const notes = notesQ.data?.notes ?? NO_NOTES;
  const chooseNote = (note: SearchNotesItem) => {
    setNoteId(note.note_id);
    setMaterialId(note.material_id);
    setQuestion((prev) => (prev.trim() ? prev : note.content));
    const params = new URLSearchParams(searchParams);
    params.set("note_id", note.note_id);
    setSearchParams(params, { replace: true });
  };

  const notesWithCards = useMemo(() => {
    return new Set((notesWithCardsQ.data?.items ?? []).map((x) => x.trim()));
  }, [notesWithCardsQ.data?.items]);

  const notesById = useMemo(() => {
    const m = new Map<string, SearchNotesItem>();
    for (const n of notes) m.set(n.note_id, n);
    return m;
  }, [notes]);

  // A blank question takes the text of the note once: when the note is chosen or gets loaded.
  const chosenNote = notesById.get(noteId);
  if (chosenNote !== askedNote) {
    setAskedNote(chosenNote);
    if (chosenNote && !question.trim()) {
      setQuestion(chosenNote.content);
    }
  }

  const noteOptions = useMemo(() => notes.map((n) => n.note_id), [notes]);
  const noteLabels = useMemo(
    () => new Map(notes.map((n) => [n.note_id, noteQuery(n.content)])),
    [notes],
  );

  const renderBody = (notesContent: ReactNode, totalCount: number) => (
    <>
      <div className="notes">
        <h3 id="srch-label" className="search-notes-label">
          Search notes | {totalCount} items
        </h3>
        {materialTitle ? <h3 className="material-title">«{materialTitle}»</h3> : null}
        {notesContent}
      </div>

      <div className="form">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            addMut.mutate();
          }}
        >
          <ComboboxRoot
            options={materialsTitles?.ids ?? []}
            value={materialId}
            onChange={(next: string) => {
              setMaterialId(next);
              setNoteId("");
              setQuestion("");
              setAnswer("");

              const p = new URLSearchParams(searchParams);
              if (next) p.set("material_id", next);
              else p.delete("material_id");
              p.delete("note_id");
              setSearchParams(p, { replace: true });
            }}
            getOptionLabel={(id) => materialsTitles?.byId[id] ?? ""}
          >
            <ComboboxInput
              aria-label="Material"
              className="input"
              placeholder="Choose a material"
              title="ID of the material"
            />
            <ComboboxList />
          </ComboboxRoot>

          <ComboboxRoot
            options={noteOptions}
            value={noteId}
            onChange={(next: string) => {
              const n = notesById.get(next);
              if (n) {
                // legacy behavior: choosing a note sets both fields
                setMaterialId(n.material_id);
                setNoteId(n.note_id);
                setQuestion("");
                setAnswer("");
                if (!question.trim()) {
                  setQuestion(n.content);
                }
                const p = new URLSearchParams(searchParams);
                p.set("material_id", n.material_id);
                p.set("note_id", n.note_id);
                setSearchParams(p, { replace: true });
                return;
              }

              // fallback if user typed a UUID that's not in current notes list
              setNoteId(next);
              const p = new URLSearchParams(searchParams);
              if (next) p.set("note_id", next);
              else p.delete("note_id");
              setSearchParams(p, { replace: true });
            }}
            getOptionLabel={(id) => noteLabels.get(id) ?? ""}
          >
            <ComboboxInput aria-label="Note" className="input" placeholder="Choose a note" />
            <ComboboxList />
          </ComboboxRoot>

          <SpellTextarea
            aria-label="Question"
            maxLength={CARD_TEXT_MAX_LENGTH}
            required
            value={question}
            onChange={setQuestion}
            className="input"
            id="input-question"
            placeholder="Enter a question"
          />

          <SpellTextarea
            aria-label="Answer"
            maxLength={CARD_TEXT_MAX_LENGTH}
            value={answer}
            onChange={setAnswer}
            className="input"
            id="input-answer"
            placeholder="Enter an answer (optional)"
          />

          <button type="submit" className="submit-button" disabled={addMut.isPending}>
            {addMut.isPending ? "Pending..." : "Add"}
          </button>
        </form>
      </div>

      {error ? <p className="error">{error}</p> : null}
    </>
  );

  return (
    <QueryStateFromResults queries={[metaQ, notesWithCardsQ]}>
      <QueryStateFromResult
        query={notesQ}
        errorRenderer={(err) =>
          renderBody(<PageLoadError pagination={notesPagination} error={err} />, 0)
        }
      >
        {(notesData) =>
          renderBody(
            <>
              <PageNav
                pagination={notesPagination}
                nextToken={notesData.next_token}
                isBusy={notesQ.isPlaceholderData}
              />
              <ul className="note-picker" id="notes-list">
                {notesData.notes.map((n) => (
                  <NoteOption
                    key={n.note_id}
                    note={n}
                    hasCard={notesWithCards.has(n.note_id)}
                    isChosen={noteId === n.note_id}
                    onChoose={chooseNote}
                  />
                ))}
              </ul>
              <PageNav
                pagination={notesPagination}
                nextToken={notesData.next_token}
                isBusy={notesQ.isPlaceholderData}
              />
            </>,
            notesData.total_count,
          )
        }
      </QueryStateFromResult>
    </QueryStateFromResults>
  );
}
