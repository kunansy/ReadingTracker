import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useEffect, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api, errorMessage, PAGE_SIZE, unwrap } from "../../api/client";
import type { GetNoteLinksItem, GetNoteResponse } from "../../api/schema";
import { ArrowLeftIcon, ArrowRightIcon } from "../../components/ArrowIcons";
import { NetworkIframe } from "../../components/NetworkIframe";
import { QueryStateFromResult } from "../../components/QueryState";
import { isUuid } from "../../utils/isUuid";
import { noteText } from "../../utils/noteText";
import { useCursorPagination, type CursorPagination } from "../../hooks/useCursorPagination";
import { useMaterial } from "../../materials/queries";
import { isLinksKeyOf, noteKeys, useNote } from "../../notes/queries";
import { NoteBlock } from "./NoteBlock";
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

interface NoteArrowProps {
  link: GetNoteLinksItem;
  label: string;
  icon: ReactNode;
}

function NoteArrow({ link, label, icon }: NoteArrowProps) {
  const text = noteText(link.info);
  return (
    <Link
      className="note-link"
      to={`/notes/${link.note_id}`}
      title={text}
      aria-label={`${label}: ${text}`}
    >
      {icon}
    </Link>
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
  // The API knows no links and no similar notes of a deleted note.
  const isDeleted = q.data?.note.is_deleted ?? false;

  const materialQ = useMaterial(q.data?.note.material_id);

  const linksPagination = useCursorPagination(PAGE_SIZE, noteId, "asc");
  const linksNextToken = linksPagination.cursor;

  const noteLinksQ = useQuery({
    queryKey: noteKeys.links(noteId, linksNextToken, linksPagination.order),
    placeholderData: (previous, previousQuery) =>
      previousQuery && isLinksKeyOf(previousQuery.queryKey, noteId)
        ? keepPreviousData(previous)
        : undefined,
    enabled: Boolean(noteId) && !isDeleted,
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
          const links = isDeleted ? undefined : noteLinksQ.data;
          const linkTo = links?.link_to;
          const linksFrom = links?.links_from ?? [];

          return (
            <>
              <div className="note-frame">
                <div className="note-frame__side note-frame__side--to">
                  {linkTo ? (
                    <NoteArrow link={linkTo} label="Linked note" icon={<ArrowLeftIcon />} />
                  ) : null}
                </div>

                <NoteBlock key={note.note_id} note={note} pageName={pageName} />

                <div className="note-frame__side note-frame__side--from">
                  {linksFrom.map((link) => (
                    <NoteArrow
                      key={link.note_id}
                      link={link}
                      label="Note linking here"
                      icon={<ArrowRightIcon />}
                    />
                  ))}
                  <LinksPager
                    pagination={linksPagination}
                    nextToken={links?.next_token}
                    isBusy={noteLinksQ.isPlaceholderData}
                  />
                </div>
              </div>

              {noteLinksQ.error && !isDeleted ? (
                <p className="error" role="alert">
                  Note links error: {errorMessage(noteLinksQ.error)}
                </p>
              ) : null}

              {isDeleted ? null : (
                <>
                  <SimilarNotes key={`similar-${noteId}`} noteId={noteId} />
                  <TagNotes key={`tags-${noteId}`} noteId={noteId} noteTags={note.tags} />
                </>
              )}

              {!isDeleted && (note.link_id || note.links_count > 0) ? (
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
