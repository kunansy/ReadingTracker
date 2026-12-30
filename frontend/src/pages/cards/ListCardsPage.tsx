import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";

import { PAGE_SIZE } from "../../api/client";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../../components/Combobox";
import { NoteContent } from "../../components/NoteContent";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { QueryStateFromResult } from "../../components/QueryState";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { cardListOptions, readCardFilters } from "../../cards/queries";
import { useMaterialsWithCardsTitles } from "../../materials/queries";
import { staggerStyle } from "../../motion/stagger";
import { locationLabels } from "../notes/locationLabels";

import "../../styles/cards/cards_list.css";

export function ListCardsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const filters = readCardFilters(searchParams);
  const { materialId, noteId } = filters;
  const pagination = useCursorPagination(PAGE_SIZE, JSON.stringify([materialId, noteId]), "desc");

  const materialsTitlesQ = useMaterialsWithCardsTitles();

  const cardsQ = useQuery({
    ...cardListOptions(filters, pagination.cursor, pagination.order),
    placeholderData: keepPreviousData,
  });

  const materialsTitles = materialsTitlesQ.data;

  const header = (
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
            options={materialsTitles?.ids ?? []}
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
            getOptionLabel={(id) => materialsTitles?.byId[id] ?? ""}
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
    </>
  );

  return (
    <QueryStateFromResult
      query={cardsQ}
      loading={<p>Loading...</p>}
      errorRenderer={(err) => (
        <>
          {header}
          <PageLoadError pagination={pagination} error={err} />
          <ScrollArrows />
        </>
      )}
    >
      {(cardsData) => (
        <>
          {header}
          <p className="total-cards"> Total {cardsData.total_count} cards found </p>

          <PageNav
            pagination={pagination}
            nextToken={cardsData.next_token}
            isBusy={cardsQ.isPlaceholderData}
          />
          <div>
            {cardsData.items.map((item, index) => {
              const { pageName, chapterName } = locationLabels(item.material_type);
              return (
                <div
                  key={item.card_id}
                  className="card hover motion-rise-in"
                  id={item.card_id}
                  style={staggerStyle(index)}
                >
                  <NoteContent className="question" content={item.question} />
                  <hr className="question-divider" />
                  <details className="answer">
                    <summary className="answer"> Show answer </summary>
                    {item.answer && <NoteContent className="answer" content={item.answer} />}
                    <NoteContent className="answer note-answer" content={item.note_content} />
                    <p className="txt material-title">
                      {" "}
                      «{item.material_title}»/{item.material_authors}/{item.material_type}{" "}
                    </p>
                    <p className="txt material-page">
                      {" "}
                      {chapterName}: {item.note_chapter}{" "}
                    </p>
                    <p className="txt material-page">
                      {" "}
                      {pageName}: {item.note_page}{" "}
                    </p>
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
            nextToken={cardsData.next_token}
            isBusy={cardsQ.isPlaceholderData}
          />
          <ScrollArrows />
        </>
      )}
    </QueryStateFromResult>
  );
}
