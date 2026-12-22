import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { api, PAGE_SIZE, unwrap } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useDebounce } from "../../lib/debounce";
import { ScrollArrows } from "../../components/ScrollArrows";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useUrlState } from "../../hooks/useUrlState";
import { CompletedMaterialCard } from "./CompletedMaterialCard";
import { MaterialSearchFields } from "../../materials/MaterialSearchFields";
import { materialKeys, useMaterialAuthors, useMaterialTags } from "../../materials/queries";
import {
  MATERIAL_SEARCH_DEBOUNCE_MS,
  readMaterialSearch,
  toMaterialFilters,
  writeMaterialSearch,
  type MaterialSearch,
} from "../../materials/search";

type OutlinedParam = "true" | "false" | "";

type CompletedSearch = MaterialSearch & { is_outlined: OutlinedParam };

function readOutlinedParam(value: string | null): OutlinedParam {
  return value === "true" || value === "false" ? value : "";
}

function readCompletedSearch(params: URLSearchParams): CompletedSearch {
  return {
    ...readMaterialSearch(params),
    is_outlined: readOutlinedParam(params.get("is_outlined")),
  };
}

export function ListCompletedMaterialsPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [formState, setFormState] = useUrlState(searchParams, readCompletedSearch);

  const debouncedForm = useDebounce(formState, MATERIAL_SEARCH_DEBOUNCE_MS);

  const filters = useMemo(
    () => ({
      ...toMaterialFilters(debouncedForm),
      is_outlined: debouncedForm.is_outlined ? debouncedForm.is_outlined === "true" : undefined,
    }),
    [debouncedForm],
  );
  const filtersKey = JSON.stringify(filters);

  const pagination = useCursorPagination(PAGE_SIZE, filtersKey, "desc");
  const nextToken = pagination.cursor;

  const q = useQuery({
    queryKey: materialKeys.completedList(filters, nextToken, pagination.order),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/materials/completed", {
          params: {
            query: {
              ...filters,
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order: pagination.order,
            },
          },
        }),
      ),
  });
  const materialTagsQ = useMaterialTags();
  const materialAuthorsQ = useMaterialAuthors();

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

  const handleOutlinedChange = (value: OutlinedParam) => {
    setFormState((prev) => ({ ...prev, is_outlined: value }));
  };

  if (q.isLoading || materialTagsQ.isLoading || materialAuthorsQ.isLoading) return <p>Loading…</p>;

  const lookupError = materialTagsQ.error ?? materialAuthorsQ.error;
  if (lookupError) return <p className="error">{lookupError.message}</p>;

  const stats = q.data?.statistics ?? [];

  return (
    <>
      <div className="form">
        <form onSubmit={onSubmit}>
          <MaterialSearchFields
            value={formState}
            onChange={(next) => setFormState((prev) => ({ ...prev, ...next }))}
            tags={materialTagsQ.data?.tags ?? []}
            authors={materialAuthorsQ.data?.authors ?? []}
          />

          <div className="outlined-checkbox">
            <label>
              <input
                type="radio"
                checked={formState.is_outlined === "true"}
                onChange={() => handleOutlinedChange("true")}
              />
              Outlined only
            </label>

            <br />

            <label>
              <input
                type="radio"
                checked={formState.is_outlined === "false"}
                onChange={() => handleOutlinedChange("false")}
              />
              Not outlined only
            </label>

            <br />

            <label>
              <input
                type="radio"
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

      {q.error ? (
        <PageLoadError pagination={pagination} error={q.error} />
      ) : (
        <>
          <PageNav
            pagination={pagination}
            nextToken={q.data?.next_token}
            isBusy={q.isPlaceholderData}
          />
          {!stats.length ? (
            <NotFoundMaterials kind="completed materials" />
          ) : (
            stats.map((ms, idx) => (
              <CompletedMaterialCard
                key={ms.material.material_id}
                stats={ms}
                position={{ index: pagination.offset + idx + 1, total: q.data?.total_count ?? 0 }}
                staggerIndex={idx}
              />
            ))
          )}
          <PageNav
            pagination={pagination}
            nextToken={q.data?.next_token}
            isBusy={q.isPlaceholderData}
          />
        </>
      )}
      <ScrollArrows />
    </>
  );
}
