import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, useCallback } from "react";
import { useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrap } from "../../api/client";
import type { AddNoteRequest } from "../../api/schema";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { QueryStateFromResult } from "../../components/QueryState";
import { isUuid } from "../../utils/isUuid";
import { SpellTextarea } from "../../components/SpellTextarea";
import { loadWithTtl, saveWithTtl } from "../../lib/ttlStorage";
import { CreatedNoteAlert } from "./CreatedNoteAlert";
import { locationLabels } from "./locationLabels";
import { type NoteDraft, parseNoteDraft, resolveNoteDraft } from "./noteDraft";
import { materialKeys, useMaterial, useMaterialTitles } from "../../materials/queries";
import { useNoteTags } from "../../notes/queries";
import { NOTE_DRAFT_KEY } from "../../notes/storage";
import {
  NOTE_CONTENT_MAX_LENGTH,
  NOTE_TITLE_MAX_LENGTH,
  TAGS_MAX_ITEMS,
} from "../../api/constraints";
import { sanitizeTagInput, toTag } from "../../tags";
import { CHAPTER_MAX_LENGTH, NOTE_PAGE_MIN } from "../../api/constraints";
import { useCelebration } from "../../motivation/useCelebration";
import { noteHint } from "../../motivation/pageHints";
import { useOverview } from "../../system/queries";

import "../../styles/notes/add_note.css";

type AddNoteForm = NoteDraft & {
  title: string;
  content: string;
  tags: string[];
  linkId: string;
};

const NOTE_DRAFT_TTL_MS = 12 * 60 * 60 * 1000;

export function AddNotePage() {
  const [searchParams] = useSearchParams();
  const initialMaterial = searchParams.get("material_id") ?? "";

  const [formData, setFormData] = useState<AddNoteForm>(() => ({
    ...resolveNoteDraft(initialMaterial, parseNoteDraft(loadWithTtl(NOTE_DRAFT_KEY))),
    title: "",
    content: "",
    tags: [],
    linkId: "",
  }));
  const [createdNoteId, setCreatedNoteId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const titlesQ = useMaterialTitles();

  const tagListQ = useNoteTags(formData.materialId);
  const materialId = initialMaterial || formData.materialId;
  const materialQ = useMaterial(materialId);

  const { pageName, chapterName } = locationLabels(materialQ.data?.material.material_type);

  const updateFormData = useCallback((updates: Partial<AddNoteForm>) => {
    setFormData((prev) => ({ ...prev, ...updates }));
    setError(null);
  }, []);

  const qc = useQueryClient();
  const celebrate = useCelebration();
  const overviewQ = useOverview();
  const addMut = useMutation({
    mutationFn: async (request: AddNoteForm) => {
      if (!isUuid(request.materialId)) {
        throw new Error("Choose a valid material (UUID)");
      }
      const linkId = request.linkId.trim();
      const title = request.title.trim();
      const body: AddNoteRequest = {
        material_id: request.materialId,
        content: request.content,
        chapter: request.chapter || "",
        page: request.page,
        tags: request.tags,
        ...(title ? { title } : {}),
        ...(isUuid(linkId) ? { link_id: linkId } : {}),
      };
      return unwrap(api.POST("/api/v1/notes/add", { body }));
    },
    onMutate: () => {
      setCreatedNoteId(null);
    },
    onSuccess: (data, request) => {
      void qc.invalidateQueries({ queryKey: materialKeys.analyticsAll });
      void celebrate("note");
      setCreatedNoteId(data.note_id);
      const { materialId, chapter, page } = request;
      const draft: NoteDraft = { materialId, chapter, page };
      saveWithTtl(NOTE_DRAFT_KEY, draft, NOTE_DRAFT_TTL_MS);
      // Fields edited while the request was in flight were not submitted, so they are kept.
      setFormData((prev) => ({
        ...prev,
        title: prev.title === request.title ? "" : prev.title,
        content: prev.content === request.content ? "" : prev.content,
        tags: prev.tags === request.tags ? [] : prev.tags,
        linkId: prev.linkId === request.linkId ? "" : prev.linkId,
      }));
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  const availableTags = tagListQ.data?.tags ?? [];
  const effect = overviewQ.data ? noteHint(overviewQ.data) : null;

  return (
    <QueryStateFromResult query={titlesQ}>
      {(titles) => {
        if (titles.ids.length === 0) {
          return (
            <div className="not-found">
              <p className="message">No materials found</p>
            </div>
          );
        }

        const form = (
          <>
            {materialQ.error ? (
              <p className="error" role="alert">
                Failed to load material: {materialQ.error.message}
              </p>
            ) : null}
            {addMut.isPending ? (
              <div className="alert success add-note-alert">Pending...</div>
            ) : createdNoteId ? (
              <CreatedNoteAlert
                noteId={createdNoteId}
                onAddLink={(linkId) => updateFormData({ linkId })}
              />
            ) : null}
            {effect ? <p className="page-hint page-hint--lead">{effect}</p> : null}
            <div className="form">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setError(null);
                  addMut.mutate(formData);
                }}
              >
                <fieldset className="fieldset">
                  <legend className="legend">Add note</legend>

                  <ComboboxRoot
                    options={titles.ids}
                    getOptionLabel={(id) => titles.byId[id] || id}
                    value={formData.materialId}
                    onChange={(id) => updateFormData({ materialId: id })}
                  >
                    <ComboboxInput
                      aria-label="Material"
                      placeholder="Choose a material"
                      className="input"
                      title="ID of the material"
                    />
                    <ComboboxList />
                  </ComboboxRoot>

                  <input
                    aria-label="Title"
                    maxLength={NOTE_TITLE_MAX_LENGTH}
                    className="input"
                    placeholder="Enter a title"
                    value={formData.title}
                    title="Title of the note"
                    onChange={(e) => updateFormData({ title: e.target.value })}
                  />

                  <SpellTextarea
                    aria-label="Content"
                    maxLength={NOTE_CONTENT_MAX_LENGTH}
                    required
                    className="input note-content-input"
                    placeholder="Enter a content"
                    value={formData.content}
                    onChange={(content) => updateFormData({ content })}
                  />

                  <ComboboxRoot
                    multiple
                    options={availableTags}
                    getOptionLabel={(tag) => `#${tag}`}
                    value={formData.tags}
                    onChange={(tags) => updateFormData({ tags })}
                    allowCreate
                    sanitizeInput={sanitizeTagInput}
                    toCreated={toTag}
                    maxSelected={TAGS_MAX_ITEMS}
                  >
                    <ComboboxInput
                      aria-label="Tags"
                      className="input"
                      placeholder="Enter tags"
                      title="Tags for the note"
                    />
                    <ComboboxList />
                  </ComboboxRoot>

                  <input
                    aria-label="Linked note id"
                    className="input"
                    placeholder="Enter a link"
                    value={formData.linkId}
                    title="Link to the other note"
                    onChange={(e) => updateFormData({ linkId: e.target.value })}
                  />

                  <input
                    aria-label={chapterName}
                    maxLength={CHAPTER_MAX_LENGTH}
                    className="input"
                    placeholder={`Enter a ${chapterName.toLowerCase()}`}
                    value={formData.chapter}
                    title={`${chapterName} where the note might be found`}
                    onChange={(e) => updateFormData({ chapter: e.target.value })}
                  />

                  <input
                    aria-label={pageName}
                    min={NOTE_PAGE_MIN}
                    step={1}
                    inputMode="numeric"
                    className="input"
                    type="number"
                    placeholder={`Enter a ${pageName.toLowerCase()}`}
                    value={formData.page || ""}
                    title={`${pageName} where the note might be found`}
                    onChange={(e) => updateFormData({ page: Number(e.target.value) || 0 })}
                  />

                  <button type="submit" className="submit-button" disabled={addMut.isPending}>
                    {addMut.isPending ? "Pending..." : "Add"}
                  </button>
                </fieldset>
              </form>
            </div>

            {error && <p className="error">{error}</p>}
          </>
        );

        // Switching materials fetches tags for the new material; keep the form mounted while they load.
        return (
          <QueryStateFromResult query={tagListQ} loading={form} empty={form}>
            {() => form}
          </QueryStateFromResult>
        );
      }}
    </QueryStateFromResult>
  );
}
