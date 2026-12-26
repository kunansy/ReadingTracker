import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";

import { api, PAGE_SIZE, unwrap } from "../../api/client";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { useMemo } from "react";
import { parseMarkdown } from "../../utils/parseMarkdown";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { cardKeys } from "../../cards/queries";
import { useMaterialsWithCardsTitles } from "../../materials/queries";
import { NO_TITLES } from "../../materials/queries";
import { staggerStyle } from "../../motion/stagger";

export function ListCardsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const materialId = searchParams.get("material_id") ?? "";
  const noteId = searchParams.get("note_id") ?? "";
  const pagination = useCursorPagination(PAGE_SIZE, JSON.stringify([materialId, noteId]), "desc");
  const nextToken = pagination.cursor;

  const materialsTitlesQ = useMaterialsWithCardsTitles();

  const cardsQ = useQuery({
    queryKey: cardKeys.list({ materialId, noteId, nextToken, order: pagination.order }),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/cards/", {
          params: {
            query: {
              material_id: materialId || undefined,
              note_id: noteId || undefined,
              next_token: nextToken,
              page_size: PAGE_SIZE,
              order: pagination.order,
            },
          },
        }),
      ),
  });

  const materialsTitles = materialsTitlesQ.data?.items ?? NO_TITLES;
  const data = cardsQ.data?.items ?? [];

  const materialOptions = useMemo(() => {
    return Object.keys(materialsTitles).sort((a, b) =>
      (materialsTitles[a] ?? "").localeCompare(materialsTitles[b] ?? ""),
    );
  }, [materialsTitles]);

  if (cardsQ.isLoading) {
    return <p>Loading...</p>;
  }

  return (
    <>
      {materialsTitlesQ.error ? (
        <p className="error" role="alert">
          Failed to load materials: {materialsTitlesQ.error.message}
        </p>
      ) : null}
      <div className="form">
        <form
          id="search-cards-form"
          action="#"
          method="get"
          onSubmit={(e) => {
            e.preventDefault();
            const p = new URLSearchParams();
            if (materialId) p.set("material_id", materialId);
            if (noteId) p.set("note_id", noteId);
            setSearchParams(p);
          }}
        >
          <ComboboxRoot
            options={materialOptions}
            value={materialId}
            clearOnErase
            onChange={(next: string) => {
              const p = new URLSearchParams(searchParams);
              if (next) p.set("material_id", next);
              else p.delete("material_id");
              // The note belongs to the material chosen before.
              p.delete("note_id");
              setSearchParams(p, { replace: true });
            }}
            getOptionLabel={(id) => materialsTitles[id] ?? ""}
          >
            <ComboboxInput
              type="search"
              aria-label="Material"
              className="input"
              placeholder="Choose a material"
              title="ID of the material"
            />
            <ComboboxList />
          </ComboboxRoot>
          <button type="submit" className="submit-button">
            Search
          </button>
        </form>
      </div>

      {noteId ? (
        <p className="total-cards">
          Cards of the note <Link to={`/notes/${noteId}`}>{noteId}</Link>.{" "}
          <Link to="/cards">Show all cards</Link>
        </p>
      ) : null}

      {cardsQ.error ? (
        <PageLoadError pagination={pagination} error={cardsQ.error} />
      ) : (
        <>
          <p className="total-cards"> Total {cardsQ.data?.total_count ?? 0} cards found </p>

          <PageNav
            pagination={pagination}
            nextToken={cardsQ.data?.next_token}
            isBusy={cardsQ.isPlaceholderData}
          />
          <div>
            {data.map((item, index) => {
              return (
                <div
                  key={item.card_id}
                  className="card hover motion-rise-in"
                  id={item.card_id}
                  style={staggerStyle(index)}
                >
                  <p
                    className="question note-content"
                    dangerouslySetInnerHTML={{ __html: parseMarkdown(item.question) }}
                  />
                  <hr className="question-divider" />
                  <details className="answer">
                    <summary className="answer"> Show answer </summary>
                    {item.answer && (
                      <p
                        className="answer note-content"
                        dangerouslySetInnerHTML={{ __html: parseMarkdown(item.answer) }}
                      />
                    )}
                    <p
                      className="answer note-answer note-content"
                      dangerouslySetInnerHTML={{ __html: parseMarkdown(item.note_content) }}
                    />
                    <p className="txt material-title">
                      {" "}
                      «{item.material_title}»/{item.material_authors}/{item.material_type}{" "}
                    </p>
                    <p className="txt material-page"> Chapter: {item.note_chapter} </p>
                    <p className="txt material-page"> Page: {item.note_page} </p>
                    <p className="txt note-id">
                      <Link className="plain-link" to={`/notes/${item.note_id}`}>
                        Note ID: {item.note_id}
                      </Link>
                    </p>
                  </details>
                </div>
              );
            })}
          </div>
          <PageNav
            pagination={pagination}
            nextToken={cardsQ.data?.next_token}
            isBusy={cardsQ.isPlaceholderData}
          />
        </>
      )}
      <ScrollArrows />
    </>
  );
}
