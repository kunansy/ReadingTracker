import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrap } from "../../api/client";
import type { SearchMode, SearchNotesItem } from "../../api/schema";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { parseMarkdown } from "../../utils/parseMarkdown";
import { NoteLinkRef, NoteTags } from "../../components/NoteRefs";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useNoteActions } from "./useNoteActions";
import { noteKeys, noteQueryOptions, useNotesMeta } from "../../notes/queries";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { useDebounce } from "../../lib/debounce";
import { sanitizeTagsQuery } from "../../tags";
import { formText } from "../../utils/formText";
import { staggerStyle } from "../../motion/stagger";

const SEARCH_PAGE_SIZE = 10;
// A ranking has no next page: its one page is longer.
const RANKED_PAGE_SIZE = 20;
const FULLTEXT_MODE: SearchMode = "fulltext";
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

function parseSearchMode(value: string | null): SearchMode {
  if (value !== null && Object.hasOwn(SEARCH_MODE_LABELS, value)) {
    return value as SearchMode;
  }
  return FULLTEXT_MODE;
}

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

function labelsForMaterialType(t: string | undefined) {
  if (t === "lecture") {
    return { pageName: "Minute", chapterName: "Chapter" };
  }
  if (t === "course") {
    return { pageName: "Lecture", chapterName: "Block" };
  }
  return { pageName: "Page", chapterName: "Chapter" };
}

interface NoteMenuTarget {
  note_id: string;
  material_id: string;
  has_cards?: boolean;
  cards_count?: number;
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
      <p
        className="note-content"
        dangerouslySetInnerHTML={{ __html: parseMarkdown(note.content) }}
      />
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

  const materialId = searchParams.get("material_id") ?? "";
  const query = searchParams.get("query") ?? "";
  const tagsQuery = searchParams.get("tags_query") ?? "";
  const chosenMode = parseSearchMode(searchParams.get("mode"));
  // Without a query there is nothing to rank by: the notes are listed.
  const mode = query ? chosenMode : FULLTEXT_MODE;
  const isRanked = mode !== FULLTEXT_MODE;
  const navigate = useNavigate();
  const pagination = useCursorPagination(
    SEARCH_PAGE_SIZE,
    JSON.stringify([materialId, query, tagsQuery, mode]),
    "asc",
  );
  const nextToken = isRanked ? undefined : pagination.cursor;
  const order = isRanked ? undefined : pagination.order;
  const rankedMode = isRanked ? mode : undefined;
  const pageSize = isRanked ? RANKED_PAGE_SIZE : SEARCH_PAGE_SIZE;

  const [hintInput, setHintInput] = useState("");
  const [tagsNotice, setTagsNotice] = useState<string | null>(null);
  const hintQuery = useDebounce(hintInput.trim(), AUTOCOMPLETE_DEBOUNCE_MS);
  const isHintEnabled = hintQuery !== "";

  const metaQ = useNotesMeta(materialId);

  const searchQ = useQuery({
    queryKey: noteKeys.search({
      materialId,
      query,
      tagsQuery,
      rankedMode,
      pageSize,
      nextToken,
      order,
    }),
    // A ranking is not shown under the name of another one.
    placeholderData: isRanked ? undefined : keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/search", {
          params: {
            query: {
              material_id: materialId || undefined,
              query: query || undefined,
              tags_query: tagsQuery || undefined,
              mode: rankedMode,
              next_token: nextToken,
              page_size: pageSize,
              order,
            },
          },
        }),
      ),
  });

  const titles = metaQ.data?.titles ?? {};
  const hasTitles = Object.keys(titles).length > 0;

  const searchData = searchQ.data;

  const foundNotes = searchData?.notes;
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

  const { deleteNote, error: actionError, dismissError } = useNoteActions();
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

  const noteMenuItems = useCallback(
    (note: NoteMenuTarget): MenuItem[] => {
      const items: MenuItem[] = [
        {
          label: "Open",
          action: () => {
            navigate(`/notes/${note.note_id}`);
          },
        },
        {
          label: "Edit",
          action: () => {
            navigate(`/notes/${note.note_id}/update`);
          },
        },
        {
          label: "Delete",
          action: () => {
            deleteNote(note.note_id);
          },
        },
        {
          label: "Add card",
          action: () => {
            navigate(`/cards/add?note_id=${note.note_id}&material_id=${note.material_id}`);
          },
        },
      ];
      if (note.has_cards) {
        items.push({
          label: `Open cards (${note.cards_count})`,
          action: () => {
            navigate(`/cards/?note_id=${encodeURIComponent(note.note_id)}`);
          },
        });
      }
      return items;
    },
    [deleteNote, navigate],
  );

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
  const hintList = isHintEnabled ? (hintsQ.data?.autocompletions ?? []) : [];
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
            el.title = note.content;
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
  }, [searchData?.notes, queryClient]);

  if (metaQ.isLoading) {
    return <p>Loading…</p>;
  }
  if (metaQ.error) {
    return <p className="error">{metaQ.error.message}</p>;
  }
  if (!hasTitles) {
    return (
      <div className="not-found">
        <p className="message"> No materials found </p>
      </div>
    );
  }

  if (searchQ.isLoading) {
    return <p>Loading…</p>;
  }
  if (searchQ.error) {
    const byWords = new URLSearchParams(searchParams);
    byWords.delete("mode");
    return (
      <>
        <PageLoadError pagination={pagination} error={searchQ.error} />
        {isRanked ? (
          <p>
            <Link to={{ search: byWords.toString() }}>Search by words</Link>
          </p>
        ) : null}
      </>
    );
  }

  const data = searchQ.data;
  if (!data) {
    return null;
  }
  // A ranking has no next page to go to.
  const pageNav = isRanked ? null : (
    <PageNav
      pagination={pagination}
      nextToken={data.next_token}
      isBusy={searchQ.isPlaceholderData}
    />
  );

  const chaptersMenu = data.chapters;
  const materialTypes = metaQ.data?.material_types ?? {};
  const materialNotes = metaQ.data?.material_notes ?? {};
  const knownTags = metaQ.data?.tags ?? [];

  return (
    <>
      {copyError ? (
        <p className="error" role="alert">
          Cannot copy the note id: {copyError}
        </p>
      ) : null}
      {actionError ? (
        <p className="error" role="alert">
          {actionError}{" "}
          <button type="button" aria-label="Dismiss error" onClick={dismissError}>
            ×
          </button>
        </p>
      ) : null}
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
              <label key={value} className="segmented__option" title={SEARCH_MODE_HINTS[value]}>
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
            {Object.entries(titles)
              .sort((a, b) => a[1].localeCompare(b[1]))
              .map(([id, title]) => (
                <option key={id} value={id}>
                  {" "}
                  «{title}»{" "}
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

      {!isRanked && Object.keys(chaptersMenu).length > 0 ? (
        <div className="menu">
          <details className="menu">
            <summary> Menu </summary>
            <div className="menu-items">
              {Object.entries(chaptersMenu)
                .sort(([a], [b]) => a.localeCompare(b))
                .map(([mid, chs]) => {
                  const mt = materialTypes[mid];
                  const chapterName = mt === "course" ? "Block" : "Chapter";
                  return (
                    <div key={mid} className="material-link">
                      <details open className="chapters">
                        <summary>
                          {" "}
                          <a className="title-link" href={`#material-${mid}`}>
                            {" "}
                            «{titles[mid] ?? "Without material"}»{" "}
                          </a>{" "}
                        </summary>
                        <div className="chapters">
                          {chs.map((ch) => (
                            <a
                              key={ch}
                              className="chapter-link"
                              href={`#material-${mid}-chapter-${ch}`}
                            >
                              {" "}
                              {chapterName} {ch}{" "}
                            </a>
                          ))}
                        </div>
                      </details>
                    </div>
                  );
                })}
            </div>
          </details>
        </div>
      ) : null}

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
              pageName={labelsForMaterialType(materialTypes[note.material_id]).pageName}
              materialTitle={titles[note.material_id] ?? "Without material"}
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
            const { pageName, chapterName } = labelsForMaterialType(mt);
            const notesCount =
              materialNotes[group.materialId] ?? group.chapters.flatMap((c) => c.notes).length;
            return (
              <div key={group.materialId} className="group">
                {gi > 0 ? <hr className="material_divider" /> : null}
                <h3 className="material_title" id={`material-${group.materialId}`}>
                  <Link
                    className="plain-link"
                    to={`/materials/completed/${group.materialId}`}
                    title="Open the material"
                  >
                    «{titles[group.materialId] ?? "Without material"}» ({notesCount})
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
      <ScrollArrows />
    </>
  );
}
