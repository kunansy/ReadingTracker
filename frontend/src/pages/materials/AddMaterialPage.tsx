import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage, unwrap } from "../../api/client";
import {
  type CreateMaterialRequest,
  type MaterialTypesEnum,
  materialTypesEnumValues,
} from "../../api/schema";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { isMaterialType } from "../../types";
import { materialKeys, useMaterialAuthors, useMaterialTags } from "../../materials/queries";
import { MATERIAL_TITLE_MAX_LENGTH, TAGS_MAX_ITEMS } from "../../api/constraints";
import { sanitizeTagInput, toTag } from "../../tags";
import { materialParser } from "../../materials/parser";
import { LINK_MAX_LENGTH, MATERIAL_PAGES_MIN } from "../../api/constraints";
import { useCelebration } from "../../motivation/useCelebration";
import { keepsOverview } from "../../system/queries";

import "../../styles/materials/add_material.css";

const PARSE_ENDPOINTS = {
  habr: "/api/v1/materials/parse/habr",
  youtube: "/api/v1/materials/parse/youtube",
} as const;

export function AddMaterialPage() {
  const [title, setTitle] = useState("");
  const [authors, setAuthors] = useState<string[]>([]);
  const [pages, setPages] = useState("");
  const [materialType, setMaterialType] = useState<MaterialTypesEnum | null>(null);
  const [tags, setTags] = useState<string[]>([]);
  const [link, setLink] = useState("");
  const [parseUrl, setParseUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();

  const materialTagsQ = useMaterialTags();
  const materialAuthorsQ = useMaterialAuthors();

  const celebrate = useCelebration();
  const parseMut = useMutation({
    meta: keepsOverview,
    mutationFn: async (url: string) => {
      const parser = materialParser(url);
      if (parser === null) {
        throw new Error("Only Habr and YouTube links can be parsed");
      }
      return unwrap(api.POST(PARSE_ENDPOINTS[parser], { body: { link: url } }));
    },
    onSuccess: (data) => {
      setTitle(data.title);
      setAuthors([data.authors]);
      if (data.duration != null) {
        setPages(String(data.duration));
      }
      setMaterialType(isMaterialType(data.type) ? data.type : "book");
      setLink(data.link);
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  const addMut = useMutation({
    mutationFn: async () => {
      if (materialType === null) {
        throw new Error("Choose the material type");
      }
      const trimmedLink = link.trim();
      const body: CreateMaterialRequest = {
        title,
        authors: authors.join(", "),
        pages: Number(pages),
        material_type: materialType,
        tags,
        ...(trimmedLink ? { link: trimmedLink } : {}),
      };
      await unwrap(api.POST("/api/v1/materials/", { body }));
    },
    onSuccess: () => {
      setTitle("");
      void celebrate("material");
      setAuthors([]);
      setPages("");
      setMaterialType(null);
      setTags([]);
      setLink("");
      setParseUrl("");
      setError(null);

      void qc.invalidateQueries({ queryKey: materialKeys.all });
    },
    onError: (e: unknown) => {
      setError(errorMessage(e));
    },
  });

  if (materialTagsQ.isLoading || materialAuthorsQ.isLoading) {
    return <p>Loading…</p>;
  }
  const err = materialTagsQ.error || materialAuthorsQ.error;
  if (err) {
    return <p className="error">{err.message}</p>;
  }

  const materialTags = materialTagsQ.data?.tags ?? [];
  const materialAuthors = materialAuthorsQ.data?.authors ?? [];

  return (
    <>
      <div className="parse-material-source">
        <fieldset className="fieldset">
          <legend className="legend"> Parse youtube or habr </legend>
          <input
            aria-label="Habr or YouTube URL"
            maxLength={LINK_MAX_LENGTH}
            id="parse-url"
            className="input"
            type="url"
            placeholder="Habr or youtube url"
            value={parseUrl}
            onChange={(e) => {
              setParseUrl(e.target.value);
            }}
          />
          <button
            id="parse-btn"
            type="button"
            className="submit-button"
            disabled={parseMut.isPending}
            onClick={() => {
              setError(null);
              if (!parseUrl.trim()) {
                return;
              }
              parseMut.mutate(parseUrl.trim());
            }}
          >
            Parse
          </button>
        </fieldset>
      </div>

      <div className="form">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            addMut.mutate();
          }}
        >
          <fieldset className="fieldset">
            <legend className="legend"> Add a material </legend>
            <input
              aria-label="Title"
              maxLength={MATERIAL_TITLE_MAX_LENGTH}
              required
              id="input-title"
              className="input altch"
              type="text"
              placeholder="Enter a title"
              name="title"
              value={title}
              title="Title of the material"
              onChange={(e) => {
                setTitle(e.target.value);
              }}
            />

            <ComboboxRoot
              value={authors}
              onChange={setAuthors}
              options={materialAuthors}
              allowCreate
              multiple
            >
              <ComboboxInput aria-label="Authors" placeholder="Enter a material authors" />
              <ComboboxList />
            </ComboboxRoot>

            <input
              aria-label="Pages"
              required
              min={MATERIAL_PAGES_MIN}
              step={1}
              inputMode="numeric"
              id="input-duration"
              className="input"
              type="number"
              placeholder="Enter a count of pages"
              name="pages"
              value={pages}
              title="Count of pages in the materials"
              onChange={(e) => {
                setPages(e.target.value);
              }}
            />

            <ComboboxRoot
              value={materialType ?? ""}
              onChange={(v) => {
                setMaterialType(isMaterialType(v) ? v : null);
              }}
              options={materialTypesEnumValues}
            >
              <ComboboxInput aria-label="Material type" placeholder="Enter a material type" />
              <ComboboxList />
            </ComboboxRoot>

            <ComboboxRoot
              value={tags}
              onChange={setTags}
              options={materialTags}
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
              aria-label="Link"
              maxLength={LINK_MAX_LENGTH}
              id="input-link"
              className="input"
              type="text"
              placeholder="Enter link"
              name="link"
              value={link}
              title="Link to the material"
              onChange={(e) => {
                setLink(e.target.value);
              }}
            />
            <button type="submit" className="submit-button" disabled={addMut.isPending}>
              {addMut.isPending ? "Pending..." : "Add"}
            </button>
          </fieldset>
        </form>
      </div>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
    </>
  );
}
