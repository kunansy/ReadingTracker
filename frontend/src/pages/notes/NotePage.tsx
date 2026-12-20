import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap } from "../../api/client";
import type { GetMaterialResponse, GetNoteLinksResponse, GetNoteResponse } from "../../api/schema";
import { ArrowLeftIcon } from "../../components/ArrowLeftIcon";
import { NetworkIframe } from "../../components/NetworkIframe";
import { NoteLinkRef, NoteTags } from "../../components/NoteRefs";
import { QueryStateFromResult } from "../../components/QueryState";
import { parseMarkdown } from "../../utils/parseMarkdown";
import { isUuid } from "../../utils/isUuid";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useMaterial } from "../../materials/queries";
import { isLinksKeyOf, noteKeys, useNote } from "../../notes/queries";
import { formatDateTime } from "../../utils/formatDate";
import { SimilarNotes } from "./SimilarNotes";

export function NotePage() {
  const { noteId: noteIdParam } = useParams();
  const [searchParams] = useSearchParams();
  const noteIdQuery = searchParams.get("note_id") ?? "";
  const [pageName, setPageName] = useState("Page");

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

  const materialQ = useMaterial(q.data?.note.material_id);

  const linksPagination = useCursorPagination(PAGE_SIZE, noteId, "asc");
  const linksNextToken = linksPagination.cursor;

  const noteLinksQ = useQuery({
    queryKey: noteKeys.links(noteId, linksNextToken, linksPagination.order),
    placeholderData: (previous, previousQuery) =>
      previousQuery && isLinksKeyOf(previousQuery.queryKey, noteId)
        ? keepPreviousData(previous)
        : undefined,
    enabled: Boolean(noteId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/links", {
          params: {
            query: {
              note_id: noteId,
              next_token: linksNextToken,
              page_size: PAGE_SIZE,
              order: linksPagination.order,
            },
          },
        }),
      ),
  });

  useEffect(() => {
    const materialType = materialQ.data?.material.material_type || "book";
    setPageName("Page");
    if (materialType === "lecture" || materialType === "audiobook") {
      setPageName("Minute");
    }
    if (materialType === "course") {
      setPageName("Lecture");
    }
  }, [materialQ.data?.material.material_type]);

  if (!noteId) {
    return <p className="error">Invalid note id</p>;
  }

  return (
    <>
      <div className="note-root-page">
        <QueryStateFromResult
          query={q}
          loading={<p>Loading note…</p>}
          errorRenderer={(err) => <p className="error">Note error: {errorMessage(err)}</p>}
        >
          {(noteResponse: GetNoteResponse | undefined) => {
            const note = noteResponse?.note;
            if (!note) {
              return <p>Note not found</p>;
            }
            const linkTo = noteLinksQ.data?.link_to;

            return (
              <>
                <div className="to-link">
                  {linkTo ? (
                    <Link
                      className="note-link"
                      to={`/notes/${linkTo.note_id}`}
                      title={linkTo.info}
                      aria-label={`Linked note: ${linkTo.info}`}
                    >
                      <ArrowLeftIcon />
                    </Link>
                  ) : null}
                </div>

                <div className={`note ${note.is_deleted ? "deleted" : ""}`} id={note.note_id}>
                  <p className="little-text">Note number: {note.note_number}</p>
                  <p className="medium-text hover">Note id: {note.note_id}</p>
                  {note.title ? <p className="note-title large-text">«{note.title}»</p> : null}
                  <p
                    className="note-content"
                    dangerouslySetInnerHTML={{ __html: parseMarkdown(note.content) }}
                  />
                  <NoteTags tags={note.tags} />
                  <NoteLinkRef linkId={note.link_id} />
                  <p className="medium-text">
                    {pageName}: {note.page} of {materialQ.data?.material.pages}
                  </p>
                  <p className="medium-text">Added at: {formatDateTime(note.added_at)}</p>
                  <hr />

                  <QueryStateFromResult
                    query={materialQ}
                    loading={<p className="medium-text">Loading material info…</p>}
                    errorRenderer={(err) => (
                      <p className="error">Material error: {errorMessage(err)}</p>
                    )}
                  >
                    {(materialResponse: GetMaterialResponse | undefined) => {
                      const material = materialResponse?.material;
                      if (!material) {
                        return <p>Material not found</p>;
                      }
                      return (
                        <>
                          <p className="medium-text">Material id: {material.material_id}</p>
                          <p className="medium-text">Material title: «{material.title}»</p>
                          <p className="medium-text">Material authors: {material.authors}</p>
                          <p className="medium-text">Material type: {material.material_type}</p>
                          <p className="medium-text">
                            Is material outlined: {material.is_outlined ? "Yes" : "No"}
                          </p>
                        </>
                      );
                    }}
                  </QueryStateFromResult>

                  <p className="medium-text" title="How many notes link to this one">
                    Links count: {note.links_count}
                  </p>

                  {note.is_deleted ? <p className="error">Deleted</p> : null}
                </div>

                <QueryStateFromResult
                  query={noteLinksQ}
                  loading={<p>Loading note links…</p>}
                  errorRenderer={(err) => (
                    <PageLoadError pagination={linksPagination} error={err} />
                  )}
                >
                  {(linksFromResponse: GetNoteLinksResponse | undefined) => {
                    const links_from = linksFromResponse?.links_from;
                    if (!links_from) {
                      return <p>Note links not found</p>;
                    }
                    return (
                      <>
                        <PageNav
                          pagination={linksPagination}
                          nextToken={linksFromResponse.next_token}
                          isBusy={noteLinksQ.isPlaceholderData}
                        />
                        {links_from.length ? (
                          <div className="from-links">
                            {links_from.map((link) => (
                              <Link
                                className="note-link"
                                key={link.note_id}
                                to={`/notes/${link.note_id}`}
                                title={link.info}
                                aria-label={`Note linking here: ${link.info}`}
                              >
                                <ArrowLeftIcon />
                              </Link>
                            ))}
                          </div>
                        ) : null}
                        <PageNav
                          pagination={linksPagination}
                          nextToken={linksFromResponse.next_token}
                          isBusy={noteLinksQ.isPlaceholderData}
                        />
                      </>
                    );
                  }}
                </QueryStateFromResult>
              </>
            );
          }}
        </QueryStateFromResult>
      </div>

      <SimilarNotes key={`similar-${noteId}`} noteId={noteId} />

      {Boolean(noteId) && isUuid(noteId) ? (
        <NetworkIframe key={noteId} noteId={noteId} title="Note links network" />
      ) : null}
    </>
  );
}
