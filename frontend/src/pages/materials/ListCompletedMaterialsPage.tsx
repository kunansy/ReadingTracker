import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { errorMessage, PAGE_SIZE } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { QueryStateFromResult } from "../../components/QueryState";
import { useDebounce } from "../../lib/debounce";
import { ScrollArrows } from "../../components/ScrollArrows";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useUrlState } from "../../hooks/useUrlState";
import { CompletedMaterialCard } from "./CompletedMaterialCard";
import { useRereadDialog } from "./useRereadDialog";
import { MaterialSearchFields } from "../../materials/MaterialSearchFields";
import { SimilarTitlesNotice } from "../../materials/SearchMatch";
import { completedListOptions, useMaterialAuthors, useMaterialTags } from "../../materials/queries";
import {
  MATERIAL_SEARCH_DEBOUNCE_MS,
  readCompletedSearch,
  toCompletedFilters,
  writeMaterialSearch,
  type CompletedSearch,
} from "../../materials/search";

import "../../styles/materials/card.css";
import "../../styles/materials/completed.css";

export function ListCompletedMaterialsPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [formState, setFormState] = useUrlState(searchParams, readCompletedSearch);

  const debouncedForm = useDebounce(formState, MATERIAL_SEARCH_DEBOUNCE_MS);

  const filters = useMemo(() => toCompletedFilters(debouncedForm), [debouncedForm]);
  const filtersKey = JSON.stringify(filters);

  const pagination = useCursorPagination(PAGE_SIZE, filtersKey, "desc");

  const q = useQuery({
    ...completedListOptions(filters, pagination.cursor, pagination.order),
    placeholderData: keepPreviousData,
  });
  const materialTagsQ = useMaterialTags();
  const materialAuthorsQ = useMaterialAuthors();
  const rereadDialog = useRereadDialog();

  const updateURL = useCallback(
    (state: CompletedSearch) => {
      const next = writeMaterialSearch(state);
      if (state.is_outlined) next.is_outlined = state.is_outlined;

      setSearchParams(next);
    },
    [setSearchParams],
  );

  const onSubmit = (e: React.SubmitEvent) => {
    e.preventDefault();
    updateURL(formState);
  };

  const handleOutlinedChange = (value: CompletedSearch["is_outlined"]) => {
    setFormState((prev) => ({ ...prev, is_outlined: value }));
  };

  const searchForm = (
    <div className="form">
      <form onSubmit={onSubmit}>
        <MaterialSearchFields
          value={formState}
          onChange={(next) => setFormState((prev) => ({ ...prev, ...next }))}
          tags={materialTagsQ.data?.tags ?? []}
          authors={materialAuthorsQ.data?.authors ?? []}
          suggestionsError={materialTagsQ.error ?? materialAuthorsQ.error}
        />

        <div className="outlined-checkbox" role="radiogroup" aria-label="Outline">
          <label>
            <input
              type="radio"
              name="is_outlined"
              checked={formState.is_outlined === "true"}
              onChange={() => handleOutlinedChange("true")}
            />
            Outlined only
          </label>

          <br />

          <label>
            <input
              type="radio"
              name="is_outlined"
              checked={formState.is_outlined === "false"}
              onChange={() => handleOutlinedChange("false")}
            />
            Not outlined only
          </label>

          <br />

          <label>
            <input
              type="radio"
              name="is_outlined"
              checked={formState.is_outlined === ""}
              onChange={() => handleOutlinedChange("")}
            />
            All
          </label>
        </div>

        <button type="submit" className="submit-button">
          Search
        </button>
      </form>
    </div>
  );

  const tail = (
    <>
      {rereadDialog.dialog}
      <ScrollArrows />
    </>
  );

  return (
    <QueryStateFromResult
      query={q}
      errorRenderer={(err) => (
        <>
          {searchForm}
          <PageLoadError pagination={pagination} error={err} />
          {tail}
        </>
      )}
    >
      {(data) => {
        const items = data.items;
        const match = { ...filters, title_match: data.title_match ?? null };

        return (
          <>
            {searchForm}
            {items.length > 0 ? <SimilarTitlesNotice match={match} /> : null}
            <PageNav
              pagination={pagination}
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />
            {items.length > 0 && rereadDialog.titlesError ? (
              <p className="error" role="alert">
                Could not load the rereads: {errorMessage(rereadDialog.titlesError)}
              </p>
            ) : null}
            {!items.length ? (
              <NotFoundMaterials kind="completed materials" />
            ) : (
              items.map((material, idx) => (
                <CompletedMaterialCard
                  key={material.material_id}
                  material={material}
                  position={{ index: pagination.offset + idx + 1, total: data.total_count }}
                  staggerIndex={idx}
                  match={match}
                  isRereading={rereadDialog.isRereading(material.material_id)}
                  onReread={rereadDialog.open}
                />
              ))
            )}
            <PageNav
              pagination={pagination}
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />
            {tail}
          </>
        );
      }}
    </QueryStateFromResult>
  );
}
