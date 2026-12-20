import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap } from "../../api/client";
import type { GetMaterialResponse, GetNoteResponse } from "../../api/schema";
import { ArrowLeftIcon, ArrowRightIcon } from "../../components/ArrowIcons";
import { NetworkIframe } from "../../components/NetworkIframe";
import { NoteLinkRef, NoteTags } from "../../components/NoteRefs";
import { QueryStateFromResult } from "../../components/QueryState";
import { parseMarkdown } from "../../utils/parseMarkdown";
import { isUuid } from "../../utils/isUuid";
import { useCursorPagination, type CursorPagination } from "../../hooks/useCursorPagination";
import { useMaterial } from "../../materials/queries";
import { isLinksKeyOf, noteKeys, useNote } from "../../notes/queries";
import { formatDateTime } from "../../utils/formatDate";
import { SimilarNotes } from "./SimilarNotes";
import { TagNotes } from "./TagNotes";

interface LinksPagerProps {
  pagination: CursorPagination;
  nextToken: string | null | undefined;
  isBusy: boolean;
}

/** Pages the notes linking here; nothing when they fit one page. */
function LinksPager({ pagination, nextToken, isBusy }: LinksPagerProps) {
  const { hasPrev, next, prev } = pagination;
  if (!hasPrev && !nextToken) {
    return null;
  }
  return (
    <div className="links-pager">
      <button
        type="button"
        className="hint-button"
        aria-label="Previous linking notes"
        disabled={!hasPrev}
        aria-disabled={isBusy}
        onClick={() => {
          if (!isBusy) prev();
        }}
      >
        ‹
      </button>
      <button
        type="button"
        className="hint-button"
        aria-label="Next linking notes"
        disabled={!nextToken}
        aria-disabled={isBusy}
        onClick={() => {
          if (!isBusy && nextToken) next(nextToken);
        }}
      >
        ›
      </button>
    </div>
  );
}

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
          const linksFrom = noteLinksQ.data?.links_from ?? [];

          return (
            <>
              <div className="note-frame">
                <div className="note-frame__side note-frame__side--to">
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

                <div className="note-frame__side note-frame__side--from">
                  {linksFrom.map((link) => (
                    <Link
                      className="note-link"
                      key={link.note_id}
                      to={`/notes/${link.note_id}`}
                      title={link.info}
                      aria-label={`Note linking here: ${link.info}`}
                    >
                      <ArrowRightIcon />
                    </Link>
                  ))}
                  <LinksPager
                    pagination={linksPagination}
                    nextToken={noteLinksQ.data?.next_token}
                    isBusy={noteLinksQ.isPlaceholderData}
                  />
                </div>
              </div>

              {noteLinksQ.error ? (
                <p className="error" role="alert">
                  Note links error: {errorMessage(noteLinksQ.error)}
                </p>
              ) : null}

              <SimilarNotes key={`similar-${noteId}`} noteId={noteId} />
              <TagNotes key={`tags-${noteId}`} noteId={noteId} noteTags={note.tags} />

              {note.link_id || note.links_count > 0 ? (
                <section className="note-network-section" aria-labelledby="links-graph-heading">
                  <h3 className="note-strip__heading" id="links-graph-heading">
                    Links graph
                  </h3>
                  <NetworkIframe
                    key={noteId}
                    noteId={noteId}
                    className="note-network"
                    title="Note links network"
                  />
                </section>
              ) : null}
            </>
          );
        }}
      </QueryStateFromResult>
    </div>
  );
}
