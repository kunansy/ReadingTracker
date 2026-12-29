import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrap } from "../../api/client";
import type { SearchMode, SearchNotesItem } from "../../api/schema";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { noteQuery, noteText } from "../../utils/noteText";
import { NoteContent } from "../../components/NoteContent";
import { NoteLinkRef, NoteTags } from "../../components/NoteRefs";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { QueryStateFromResult } from "../../components/QueryState";
import { chapterLabel, fromOptionValue, toOptionValue } from "./chapters";
import { ChaptersNav } from "./ChaptersNav";
import { locationLabels } from "./locationLabels";
import { NoteActionError } from "./NoteActionError";
import { useNoteActions } from "./useNoteActions";
import { useNoteMenuItems } from "./useNoteMenuItems";
import { noteKeys, noteQueryOptions, useNotesMeta } from "../../notes/queries";
import {
  FULLTEXT_MODE,
  notesSearchOptions,
  parseSearchMode,
  readNotesSearch,
  SEARCH_PAGE_SIZE,
} from "../../notes/search";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useDebounce } from "../../lib/debounce";
import { sanitizeTagsQuery } from "../../tags";
import { formText } from "../../utils/formText";
import { browserPrefersReducedMotion } from "../../motion/reducedMotion";
import { staggerStyle } from "../../motion/stagger";

import "../../styles/notes/notes.css";
import "../../styles/notes/chapters_nav.css";

const SEARCH_MODE_LABELS: Record<SearchMode, string> = {
  fulltext: "By words",
  semantic: "By meaning",
  hybrid: "By words and meaning",
};
const SEARCH_MODE_HINTS: Record<SearchMode, string> = {
  fulltext: "The notes with the words of the query",
  semantic: "The notes about the same thing, whatever their words are",
  hybrid: "Both rankings fused: the notes with the words and the notes about the same thing",
};
const SEARCH_MODES = Object.keys(SEARCH_MODE_LABELS) as SearchMode[];
const AUTOCOMPLETE_LIMIT = 5;
const AUTOCOMPLETE_DEBOUNCE_MS = 250;

function groupNotesByMaterialAndChapter(notes: SearchNotesItem[]) {
  const order: string[] = [];
  const seen = new Set<string>();
  for (const n of notes) {
    if (!seen.has(n.material_id)) {
      seen.add(n.material_id);
      order.push(n.material_id);
    }
  }
  const out: {
    materialId: string;
    chapters: { chapter: string; notes: SearchNotesItem[] }[];
  }[] = [];
  for (const materialId of order) {
    const matNotes = notes.filter((x) => x.material_id === materialId);
    const byChapter = new Map<number, SearchNotesItem[]>();
    for (const n of matNotes) {
      const k = n.chapter_int;
      const arr = byChapter.get(k) ?? [];
      arr.push(n);
      byChapter.set(k, arr);
    }
    const chapters = [...byChapter.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([, chNotes]) => {
        const sorted = [...chNotes].sort((a, b) => a.page - b.page);
        return { chapter: sorted[0]?.chapter ?? "", notes: sorted };
      });
    out.push({ materialId, chapters });
  }
  return out;
}

function RankBadge({ rank, total }: { rank: number; total: number }) {
  return (
    <span className="rank-badge" aria-label={`Rank ${rank} of ${total}`}>
      #{rank}
    </span>
  );
}

interface FoundNoteProps {
  note: SearchNotesItem;
  position: ReactNode;
  /** 0-based position in the list; staggers the entrance. */
  staggerIndex: number;
  pageName: string;
  menuItems: () => MenuItem[];
  onCopyId: () => void;
  materialTitle?: string;
}

function FoundNote({
  note,
  position,
  staggerIndex,
  pageName,
  menuItems,
  onCopyId,
  materialTitle,
}: FoundNoteProps) {
  const { triggers } = useContextMenu();
  return (
    <div
      className="note hover motion-rise-in"
      id={note.note_id}
      style={staggerStyle(staggerIndex)}
      {...triggers(menuItems)}
    >
      <ActionsButton getItems={menuItems} />
      <p className="little-text"> {position} </p>
      <p className="little-text note-id-row hover">
        <button type="button" className="plain-button" title="Copy the note id" onClick={onCopyId}>
          Note id: {note.note_id}
        </button>
      </p>
      {materialTitle ? (
        <p className="medium-text">
          <Link
            className="plain-link"
            to={`/materials/completed/${note.material_id}`}
            title="Open the material"
          >
            «{materialTitle}»
          </Link>
        </p>
      ) : null}
      {note.title ? <p className="note-title large-text"> «{note.title}» </p> : null}
      <NoteContent content={note.content} matchedWords={note.matched_words} />
      <NoteTags tags={note.tags} />
      <NoteLinkRef linkId={note.link_id} />
      <p className="note-page">
        {" "}
        {pageName}: {note.page}{" "}
      </p>
      <p className="medium-text" title="How many notes link to this one">
        {" "}
        Links count: {note.links_count}{" "}
      </p>
    </div>
  );
}

export function SearchNotesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const notesRootRef = useRef<HTMLDivElement>(null);
  const resultsRef = useRef<HTMLDivElement>(null);

  const search = readNotesSearch(searchParams);
  const { materialId, chapter, query, tagsQuery, mode } = search;
  const isRanked = mode !== FULLTEXT_MODE;
  const navigate = useNavigate();
  const pagination = useCursorPagination(
    SEARCH_PAGE_SIZE,
    JSON.stringify([materialId, chapter, query, tagsQuery, mode]),
    "asc",
  );

  const [hintInput, setHintInput] = useState("");
  const [tagsNotice, setTagsNotice] = useState<string | null>(null);
  const hintQuery = useDebounce(hintInput.trim(), AUTOCOMPLETE_DEBOUNCE_MS);
  const isHintEnabled = hintQuery !== "";

  const metaQ = useNotesMeta(materialId);

  const searchQ = useQuery({
    ...notesSearchOptions(search, pagination.cursor, pagination.order),
    // A ranking is not shown under the name of another one.
    ...(isRanked ? {} : { placeholderData: keepPreviousData }),
  });

  const foundNotes = searchQ.data?.notes;
  const grouped = useMemo(
    () => (foundNotes ? groupNotesByMaterialAndChapter(foundNotes) : []),
    [foundNotes],
  );

  const indexByNoteId = useMemo(() => {
    const m = new Map<string, number>();
    let i = pagination.offset;
    for (const g of grouped) {
      for (const ch of g.chapters) {
        for (const n of ch.notes) {
          i += 1;
          m.set(n.note_id, i);
        }
      }
    }
    return m;
  }, [grouped, pagination.offset]);

  const { deleteNote, restoreNote, error: actionError, dismissError } = useNoteActions();
  const queryClient = useQueryClient();
  const [copyError, setCopyError] = useState<string | null>(null);

  const copyNoteId = async (noteId: string) => {
    try {
      await navigator.clipboard.writeText(noteId);
      setCopyError(null);
    } catch (err) {
      setCopyError(errorMessage(err));
    }
  };

  const sharedMenuItems = useNoteMenuItems({ deleteNote, restoreNote });
  const noteMenuItems = (note: SearchNotesItem): MenuItem[] => [
    {
      label: "Open",
      action: () => {
        navigate(`/notes/${note.note_id}`);
      },
    },
    ...sharedMenuItems(note),
  ];

  const hintsQ = useQuery({
    queryKey: noteKeys.autocomplete(hintQuery),
    enabled: isHintEnabled,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/autocompletion", {
          params: { query: { query: hintQuery, limit: AUTOCOMPLETE_LIMIT } },
        }),
      ),
  });
  const autocompletions = hintsQ.data?.autocompletions;
  const hints = useMemo(
    () => [...new Set(autocompletions?.map(noteQuery))].filter(Boolean),
    [autocompletions],
  );
  const hintList = isHintEnabled ? hints : [];
  const hintError = isHintEnabled && hintsQ.error ? errorMessage(hintsQ.error) : null;

  useEffect(() => {
    const root = notesRootRef.current;
    if (!root) {
      return;
    }
    const links = root.querySelectorAll<HTMLElement>("p[data-link-id]");
    const cleanups: (() => void)[] = [];
    for (const el of links) {
      const linkId = el.dataset.linkId;
      if (!linkId) {
        continue;
      }
      const onEnter = async () => {
        try {
          const { note } = await queryClient.query(noteQueryOptions(linkId));
          if (note.content) {
            el.title = noteText(note.content);
          }
        } catch (err) {
          el.title = `Preview unavailable: ${errorMessage(err)}`;
        }
      };
      const listener = () => {
        void onEnter();
      };
      el.addEventListener("mouseenter", listener);
      cleanups.push(() => {
        el.removeEventListener("mouseenter", listener);
      });
    }
    return () => {
      for (const c of cleanups) {
        c();
      }
    };
  }, [foundNotes, queryClient]);

  return (
    <QueryStateFromResult query={metaQ}>
      {(metaData) => {
        const titles = metaData.titles;
        if (titles.ids.length === 0) {
          return (
            <div className="not-found">
              <p className="message"> No materials found </p>
            </div>
          );
        }

        const materialTypes = metaData.material_types;
        const materialNotes = metaData.material_notes;
        const knownTags = metaData.tags;

        return (
          <QueryStateFromResult
            query={searchQ}
            errorRenderer={(err) => {
              const byWords = new URLSearchParams(searchParams);
              byWords.delete("mode");
              return (
                <>
                  <PageLoadError pagination={pagination} error={err} />
                  {isRanked ? (
                    <p>
                      <Link to={{ search: byWords.toString() }}>Search by words</Link>
                    </p>
                  ) : null}
                </>
              );
            }}
          >
            {(data) => {
              // A ranking has no next page to go to.
              const pageNav = isRanked ? null : (
                <PageNav
                  pagination={pagination}
                  nextToken={data.next_token}
                  isBusy={searchQ.isPlaceholderData}
                />
              );

              // The API writes an id in lower case, whatever the URL has.
              const materialKey = materialId.toLowerCase();
              const chapters = data.chapters[materialKey] ?? [];
              const hasChapterChoice =
                materialId !== "" && (chapters.length > 1 || chapter !== null);
              const hasChaptersNav = hasChapterChoice && !isRanked;
              // The query may leave the chosen chapter without notes, and so out of the list.
              const isChapterListed = chapter === null || chapters.includes(chapter);
              const chapterOptions = isChapterListed
                ? [null, ...chapters]
                : [null, chapter, ...chapters];
              const showResultsStart = () => {
                const results = resultsRef.current;
                if (!results) {
                  return;
                }
                // The margin is what the sticky header covers.
                const margin = Number.parseFloat(getComputedStyle(results).scrollMarginTop) || 0;
                if (results.getBoundingClientRect().top < margin) {
                  results.scrollIntoView({
                    behavior: browserPrefersReducedMotion() ? "auto" : "smooth",
                  });
                }
              };
              const materialChapterName = locationLabels(materialTypes[materialKey]).chapterName;

              return (
                <>
                  {copyError ? (
                    <p className="error" role="alert">
                      Cannot copy the note id: {copyError}
                    </p>
                  ) : null}
                  <NoteActionError error={actionError} dismissError={dismissError} />
                  <div className="form">
                    <form
                      key={`${materialId}|${query}|${tagsQuery}|${mode}`}
                      id="search-notes-form"
                      action="#"
                      method="get"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const fd = new FormData(e.currentTarget);
                        const next = new URLSearchParams();
                        const mid = formText(fd, "material_id").trim();
                        const q = formText(fd, "query").trim();
                        const tags = sanitizeTagsQuery(formText(fd, "tags_query"));
                        const tq = tags.value;
                        const nextMode = parseSearchMode(formText(fd, "mode"));
                        setTagsNotice(tags.notice);
                        if (mid) {
                          next.set("material_id", mid);
                        }
                        // The chapters offered are the ones of the material that is searched now.
                        const nextChapter = fromOptionValue(formText(fd, "chapter"));
                        if (mid === materialId && nextChapter !== null) {
                          next.set("chapter", nextChapter);
                        }
                        if (q) {
                          next.set("query", q);
                        }
                        if (tq) {
                          next.set("tags_query", tq);
                        }
                        if (q && nextMode !== FULLTEXT_MODE) {
                          next.set("mode", nextMode);
                        }
                        setSearchParams(next);
                      }}
                    >
                      <input
                        aria-label="Material"
                        className="input"
                        list="books"
                        name="material_id"
                        defaultValue={materialId}
                        placeholder="Choose a material"
                      />
                      {hasChapterChoice ? (
                        <select
                          // The menu changes the chapter too; the rest of the form keeps what is typed.
                          key={toOptionValue(chapter)}
                          aria-label="Chapter"
                          className="input"
                          name="chapter"
                          defaultValue={toOptionValue(chapter)}
                        >
                          {chapterOptions.map((option) => (
                            <option key={toOptionValue(option)} value={toOptionValue(option)}>
                              {chapterLabel(option, materialChapterName)}
                            </option>
                          ))}
                        </select>
                      ) : null}
                      <input
                        aria-label="Query"
                        id="search-hints"
                        className="input"
                        list="search-note-hints"
                        name="query"
                        defaultValue={query}
                        placeholder="Enter a query"
                        onChange={(e) => {
                          setHintInput(e.currentTarget.value);
                        }}
                      />
                      <datalist id="search-note-hints">
                        {hintList.map((h) => (
                          <option key={h} value={h} />
                        ))}
                      </datalist>
                      {hintError ? (
                        <p className="error" role="alert">
                          Autocomplete unavailable: {hintError}
                        </p>
                      ) : null}
                      <fieldset className="segmented">
                        <legend className="visually-hidden">Search mode</legend>
                        {SEARCH_MODES.map((value) => (
                          <label
                            key={value}
                            className="segmented__option"
                            title={SEARCH_MODE_HINTS[value]}
                          >
                            <input
                              type="radio"
                              className="visually-hidden"
                              name="mode"
                              value={value}
                              defaultChecked={value === mode}
                            />
                            {SEARCH_MODE_LABELS[value]}
                          </label>
                        ))}
                      </fieldset>
                      <input
                        aria-label="Tags"
                        className="input"
                        list="tags"
                        name="tags_query"
                        defaultValue={tagsQuery}
                        placeholder="Enter tags"
                        aria-describedby={tagsNotice ? "tags-query-notice" : undefined}
                      />
                      <small id="tags-query-notice" aria-live="polite">
                        {tagsNotice}
                      </small>
                      <datalist id="tags">
                        {knownTags.map((tag) => (
                          <option key={tag} value={tag}>
                            {" "}
                            #{tag}{" "}
                          </option>
                        ))}
                      </datalist>
                      <datalist id="books">
                        {titles.ids.map((id) => (
                          <option key={id} value={id}>
                            {" "}
                            «{titles.byId[id]}»{" "}
                          </option>
                        ))}
                      </datalist>
                      <button type="submit" className="submit-button">
                        {" "}
                        Search{" "}
                      </button>
                    </form>
                  </div>

                  {data.corrected_query ? (
                    <p className="medium-text" role="status">
                      Nothing found for «{query}». Showing the notes for «{data.corrected_query}».
                    </p>
                  ) : null}

                  <div
                    ref={resultsRef}
                    className={
                      hasChaptersNav
                        ? "notes-results notes-results--with-chapters"
                        : "notes-results"
                    }
                  >
                    {hasChaptersNav ? (
                      <ChaptersNav
                        key={materialId}
                        chapters={chapters}
                        selected={chapter}
                        chapterName={materialChapterName}
                        onSelect={showResultsStart}
                      />
                    ) : null}
                    <div className="notes-results__list">
                      {isRanked && data.notes.length > 0 ? (
                        <p className="ranking-chip" role="status">
                          Ranked by relevance · {data.notes.length}
                        </p>
                      ) : null}
                      {pageNav}
                      {data.notes.length === 0 ? (
                        <div className="not-found">
                          <p className="message"> No notes found </p>
                        </div>
                      ) : isRanked ? (
                        <div ref={notesRootRef}>
                          {data.notes.map((note, index) => (
                            <FoundNote
                              key={note.note_id}
                              note={note}
                              position={<RankBadge rank={index + 1} total={data.notes.length} />}
                              staggerIndex={index}
                              pageName={locationLabels(materialTypes[note.material_id]).pageName}
                              materialTitle={titles.byId[note.material_id] ?? "Without material"}
                              menuItems={() => noteMenuItems(note)}
                              onCopyId={() => {
                                void copyNoteId(note.note_id);
                              }}
                            />
                          ))}
                        </div>
                      ) : (
                        <div ref={notesRootRef}>
                          {grouped.map((group, gi) => {
                            const mt = materialTypes[group.materialId];
                            const { pageName, chapterName } = locationLabels(mt);
                            const materialNotesCount =
                              materialNotes[group.materialId] ??
                              group.chapters.flatMap((c) => c.notes).length;
                            const notesCount =
                              chapter === null ? materialNotesCount : data.total_count;
                            return (
                              <div key={group.materialId} className="group">
                                {gi > 0 ? <hr className="material_divider" /> : null}
                                <h3 className="material_title" id={`material-${group.materialId}`}>
                                  <Link
                                    className="plain-link"
                                    to={`/materials/completed/${group.materialId}`}
                                    title="Open the material"
                                  >
                                    «{titles.byId[group.materialId] ?? "Without material"}» (
                                    {materialNotesCount})
                                  </Link>
                                </h3>
                                {group.chapters.map((ch) => (
                                  <div key={`${group.materialId}-${ch.chapter}`}>
                                    <h4
                                      className="chapter_number"
                                      id={`material-${group.materialId}-chapter-${ch.chapter}`}
                                    >
                                      {" "}
                                      {chapterName}: {ch.chapter}{" "}
                                    </h4>
                                    {ch.notes.map((note) => (
                                      <FoundNote
                                        key={note.note_id}
                                        note={note}
                                        position={`${indexByNoteId.get(note.note_id) ?? 0} / ${notesCount}`}
                                        staggerIndex={(indexByNoteId.get(note.note_id) ?? 1) - 1}
                                        pageName={pageName}
                                        menuItems={() => noteMenuItems(note)}
                                        onCopyId={() => {
                                          void copyNoteId(note.note_id);
                                        }}
                                      />
                                    ))}
                                  </div>
                                ))}
                              </div>
                            );
                          })}
                        </div>
                      )}
                      {pageNav}
                    </div>
                  </div>
                  <ScrollArrows />
                </>
              );
            }}
          </QueryStateFromResult>
        );
      }}
    </QueryStateFromResult>
  );
}
