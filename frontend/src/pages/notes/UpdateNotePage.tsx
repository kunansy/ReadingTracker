import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrapEmpty } from "../../api/client";
import type { UpdateNoteRequest } from "../../api/schema";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { isUuid } from "../../utils/isUuid";
import { SpellTextarea } from "../../components/SpellTextarea";
import { materialKeys, useMaterialTitles } from "../../materials/queries";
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

  const noteId = [noteIdParam, searchParams.get("note_id")]
    .map((id) => (id ?? "").trim())
    .find(isUuid);
  if (!noteId) {
    return <p className="error">Invalid note id</p>;
  }
  return <UpdateNoteForm key={noteId} noteId={noteId} />;
}

function UpdateNoteForm({ noteId }: { noteId: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();

  const [materialId, setMaterialId] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [linkId, setLinkId] = useState("");
  const [chapter, setChapter] = useState("");
  const [page, setPage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isFilled, setIsFilled] = useState(false);

  const q = useNote(noteId);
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

  // The form is filled once: a background refetch must not overwrite what is typed.
  const note = q.data?.note;
  if (note && !q.isFetching && !isFilled) {
    setIsFilled(true);
    setMaterialId(note.material_id);
    setTitle(note.title ?? "");
    setContent(note.content);
    setTags(note.tags);
    setLinkId(note.link_id ?? "");
    setChapter(note.chapter);
    setPage(String(note.page));
  }

  const loadError = q.error || materialTitlesQ.error || noteTagsQ.error;
  if (loadError) {
    return <p className="error">{loadError.message}</p>;
  }
  if (!isFilled || materialTitlesQ.isLoading || noteTagsQ.isLoading) {
    return <p>Loading…</p>;
  }

  const isDeleted = note?.is_deleted ?? false;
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

      {note && !isDeleted ? (
        <>
          <SimilarNotes key={`similar-${noteId}`} noteId={noteId} pick={notePick} />
          <TagNotes key={`tags-${noteId}`} noteId={noteId} noteTags={note.tags} pick={notePick} />
        </>
      ) : null}

      {error ? <p className="error">{error}</p> : null}
    </>
  );
}
