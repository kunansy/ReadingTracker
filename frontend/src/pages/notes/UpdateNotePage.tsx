import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrap, unwrapEmpty } from "../../api/client";
import type { UpdateNoteRequest } from "../../api/schema";
import { CelebrateButton } from "../../components/CelebrateButton";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { isUuid } from "../../utils/isUuid";
import { SpellTextarea } from "../../components/SpellTextarea";
import { useMaterialTitles } from "../../materials/queries";
import { noteKeys, useNote, useNoteTags } from "../../notes/queries";
import {
  NOTE_CONTENT_MAX_LENGTH,
  NOTE_TITLE_MAX_LENGTH,
  TAGS_MAX_ITEMS,
} from "../../api/constraints";
import { sanitizeTagInput, toTag } from "../../tags";
import { NO_TITLES } from "../../materials/queries";
import { CHAPTER_MAX_LENGTH, NOTE_PAGE_MIN } from "../../api/constraints";

export function UpdateNotePage() {
  const qc = useQueryClient();
  const navigate = useNavigate();

  const { noteId: noteIdParam } = useParams();
  const [searchParams] = useSearchParams();
  const noteIdQuery = searchParams.get("note_id") ?? "";

  const [materialId, setMaterialId] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [linkId, setLinkId] = useState("");
  const [chapter, setChapter] = useState("");
  const [page, setPage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loadedNoteId, setLoadedNoteId] = useState<string | null>(null);

  const noteId = useMemo(() => {
    const fromParam = (noteIdParam ?? "").trim();
    if (fromParam && isUuid(fromParam)) {
      return fromParam;
    }
    const fromQuery = noteIdQuery.trim();
    if (fromQuery && isUuid(fromQuery)) {
      return fromQuery;
    }
    return "";
  }, [noteIdParam, noteIdQuery]);

  const q = useNote(noteId);
  const materialTitlesQ = useMaterialTitles();
  const noteTagsQ = useNoteTags(materialId, { requireMaterial: true });
  const possibleLinksQ = useQuery({
    queryKey: noteKeys.possibleLinks(noteId),
    enabled: Boolean(noteId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/notes/possible-links", { params: { query: { note_id: noteId } } })),
  });

  const updateMut = useMutation({
    mutationFn: async () => {
      if (!noteId || !isUuid(noteId)) {
        throw new Error("Missing note_id");
      }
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
      await qc.invalidateQueries({ queryKey: noteKeys.all });
      navigate(`/notes/${noteId}`);
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  const titles = materialTitlesQ.data?.items ?? NO_TITLES;
  const materialOptions = useMemo(() => {
    return Object.keys(titles).sort((a, b) => (titles[a] ?? "").localeCompare(titles[b] ?? ""));
  }, [titles]);

  // The form is filled once per note: a background refetch must not overwrite what is typed.
  useEffect(() => {
    const n = q.data?.note;
    if (!n || q.isFetching || loadedNoteId === noteId) {
      return;
    }
    setLoadedNoteId(noteId);
    setMaterialId(n.material_id);
    setTitle(n.title ?? "");
    setContent(n.content);
    setTags(n.tags);
    setLinkId(n.link_id ?? "");
    setChapter(n.chapter);
    setPage(String(n.page));
  }, [q.data, q.isFetching, noteId, loadedNoteId]);

  if (!noteId) {
    return <p className="error">Invalid note id</p>;
  }
  const loadError = q.error || materialTitlesQ.error || noteTagsQ.error;
  if (loadError) {
    return <p className="error">{loadError.message}</p>;
  }
  if (loadedNoteId !== noteId || materialTitlesQ.isLoading || noteTagsQ.isLoading) {
    return <p>Loading…</p>;
  }

  const isDeleted = q.data?.note.is_deleted ?? false;
  const noteTags = noteTagsQ.data?.tags ?? [];

  return (
    <>
      {isDeleted ? <p className="error">This note is deleted. Editing may be unsafe.</p> : null}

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
              options={materialOptions}
              value={materialId}
              onChange={(next) => {
                setMaterialId(next);
              }}
              getOptionLabel={(id) => titles[id] ?? ""}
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
            <CelebrateButton type="submit" className="submit-button" disabled={updateMut.isPending}>
              {updateMut.isPending ? "Pending..." : "Save"}
            </CelebrateButton>
          </fieldset>
        </form>
      </div>

      {possibleLinksQ.error ? (
        <p className="error" role="alert">
          Failed to load possible links: {possibleLinksQ.error.message}
        </p>
      ) : null}
      {possibleLinksQ.data?.items.length ? (
        <div className="links-list">
          {possibleLinksQ.data.items.map((link) => (
            <button
              type="button"
              key={link.note_id}
              className="plain-button links-list-item"
              title={link.title ?? undefined}
              onClick={() => {
                setLinkId(link.note_id);
              }}
            >
              {link.content}
            </button>
          ))}
        </div>
      ) : null}

      {error ? <p className="error">{error}</p> : null}
    </>
  );
}
