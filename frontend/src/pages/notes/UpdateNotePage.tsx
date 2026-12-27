import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrapEmpty } from "../../api/client";
import type { GetNoteResponse, UpdateNoteRequest } from "../../api/schema";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { useLoadedOnce } from "../../hooks/useLoadedOnce";
import { isUuid } from "../../utils/isUuid";
import { SpellTextarea } from "../../components/SpellTextarea";
import { materialKeys, useMaterialTitles } from "../../materials/queries";
import { noteIdOf } from "../../notes/noteId";
import { noteKeys, useNote, useNoteTags } from "../../notes/queries";
import { SimilarNotes } from "./SimilarNotes";
import { TagNotes } from "./TagNotes";
import {
  NOTE_CONTENT_MAX_LENGTH,
  NOTE_TITLE_MAX_LENGTH,
  TAGS_MAX_ITEMS,
} from "../../api/constraints";
import { sanitizeTagInput, toTag } from "../../tags";
import { CHAPTER_MAX_LENGTH, NOTE_PAGE_MIN } from "../../api/constraints";
import { useCelebration } from "../../motivation/useCelebration";

import "../../styles/notes/add_note.css";

export function UpdateNotePage() {
  const { noteId: noteIdParam } = useParams();
  const [searchParams] = useSearchParams();

  const noteId = noteIdOf(noteIdParam, searchParams);
  if (!noteId) {
    return <p className="error">Invalid note id</p>;
  }
  return <LoadedNoteForm key={noteId} noteId={noteId} />;
}

function LoadedNoteForm({ noteId }: { noteId: string }) {
  const q = useNote(noteId);
  const isLoaded = useLoadedOnce(q);
  const note = q.data?.note;

  if (!note || !isLoaded) {
    if (q.error) {
      return <p className="error">{q.error.message}</p>;
    }
    return <p>Loading…</p>;
  }
  return <UpdateNoteForm note={note} noteError={q.error} />;
}

interface UpdateNoteFormProps {
  /** The fields start from it; what it becomes after a refetch does not reach them. */
  note: GetNoteResponse["note"];
  noteError: Error | null;
}

function UpdateNoteForm({ note, noteError }: UpdateNoteFormProps) {
  const noteId = note.note_id;
  const qc = useQueryClient();
  const navigate = useNavigate();

  const [materialId, setMaterialId] = useState(note.material_id);
  const [title, setTitle] = useState(note.title ?? "");
  const [content, setContent] = useState(note.content);
  const [tags, setTags] = useState(note.tags);
  const [linkId, setLinkId] = useState(note.link_id ?? "");
  const [chapter, setChapter] = useState(note.chapter);
  const [page, setPage] = useState(String(note.page));
  const [error, setError] = useState<string | null>(null);

  const materialTitlesQ = useMaterialTitles();
  const noteTagsQ = useNoteTags(materialId, { requireMaterial: true });
  const notePick = { selectedId: linkId.trim(), onPick: setLinkId };

  const celebrate = useCelebration();
  const updateMut = useMutation({
    mutationFn: async () => {
      if (!isUuid(materialId)) {
        throw new Error("Choose a valid material (UUID)");
      }
      const body: UpdateNoteRequest = {
        material_id: materialId,
        title: title.trim() ? title.trim() : null,
        content,
        tags,
        link_id: linkId.trim() && isUuid(linkId.trim()) ? linkId.trim() : null,
        chapter: chapter || "",
        page: page === "" ? 0 : Number(page),
      };
      await unwrapEmpty(
        api.PATCH("/api/v1/notes/{note_id}", { params: { path: { note_id: noteId } }, body }),
      );
    },
    onSuccess: async () => {
      setError(null);
      void celebrate("note-update");
      // The note may have moved to another material.
      void qc.invalidateQueries({ queryKey: materialKeys.analyticsAll });
      await qc.invalidateQueries({ queryKey: noteKeys.all });
      navigate(`/notes/${noteId}`);
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  const titles = materialTitlesQ.data;

  const loadError = noteError || materialTitlesQ.error || noteTagsQ.error;
  if (loadError) {
    return <p className="error">{loadError.message}</p>;
  }
  if (materialTitlesQ.isLoading || noteTagsQ.isLoading) {
    return <p>Loading…</p>;
  }

  const isDeleted = note.is_deleted;
  const noteTags = noteTagsQ.data?.tags ?? [];

  return (
    <>
      {isDeleted ? (
        <p className="error" role="alert">
          This note is deleted. <Link to={`/notes/${noteId}`}>Restore it</Link> to save changes.
        </p>
      ) : null}

      <div className="form">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            updateMut.mutate();
          }}
        >
          <fieldset className="fieldset">
            <legend className="legend"> Update </legend>

            <ComboboxRoot
              options={titles?.ids ?? []}
              value={materialId}
              onChange={(next) => {
                setMaterialId(next);
              }}
              getOptionLabel={(id) => titles?.byId[id] ?? ""}
            >
              <ComboboxInput
                aria-label="Material"
                className="input"
                placeholder="Choose a material"
              />
              <ComboboxList />
            </ComboboxRoot>
            <input
              aria-label="Title"
              maxLength={NOTE_TITLE_MAX_LENGTH}
              className="input"
              placeholder="Enter a title"
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
              }}
            />

            <SpellTextarea
              aria-label="Content"
              maxLength={NOTE_CONTENT_MAX_LENGTH}
              required
              className="input note-content-input"
              placeholder="Enter a content"
              value={content}
              onChange={setContent}
            />

            <ComboboxRoot
              value={tags}
              onChange={(e) => {
                setTags(e);
              }}
              options={noteTags}
              multiple
              allowCreate
              sanitizeInput={sanitizeTagInput}
              toCreated={toTag}
              maxSelected={TAGS_MAX_ITEMS}
            >
              <ComboboxInput aria-label="Tags" placeholder="Enter tags" />
              <ComboboxList />
            </ComboboxRoot>
            <input
              aria-label="Linked note id"
              className="input"
              placeholder="Enter a link"
              value={linkId}
              onChange={(e) => {
                setLinkId(e.target.value);
              }}
            />
            <input
              aria-label="Chapter"
              maxLength={CHAPTER_MAX_LENGTH}
              className="input"
              placeholder="Enter a chapter"
              value={chapter}
              onChange={(e) => {
                setChapter(e.target.value);
              }}
            />
            <input
              aria-label="Page"
              min={NOTE_PAGE_MIN}
              step={1}
              inputMode="numeric"
              className="input"
              type="number"
              placeholder="Enter a page number"
              value={page}
              onChange={(e) => {
                setPage(e.target.value);
              }}
            />
            <button
              type="submit"
              className="submit-button"
              disabled={updateMut.isPending || isDeleted}
            >
              {updateMut.isPending ? "Pending..." : "Save"}
            </button>
          </fieldset>
        </form>
      </div>

      {!isDeleted ? (
        <>
          <SimilarNotes key={`similar-${noteId}`} noteId={noteId} pick={notePick} />
          <TagNotes key={`tags-${noteId}`} noteId={noteId} noteTags={note.tags} pick={notePick} />
        </>
      ) : null}

      {error ? <p className="error">{error}</p> : null}
    </>
  );
}
