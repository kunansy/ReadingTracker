import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { isInteractiveTarget } from "../../utils/isInteractiveTarget";

import { api, PAGE_SIZE, unwrap, unwrapEmpty } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { materialKeys } from "../../materials/queries";
import { formatDate } from "../../utils/formatDate";
import { staggerStyle } from "../../motion/stagger";
import { useCelebration } from "../../motivation/useCelebration";
import { repeatHeadline } from "../../motivation/pageHints";
import { useOverview } from "../../system/queries";

export function ListRepeatMaterialsPage() {
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const { triggers } = useContextMenu();

  const onlyOutlined =
    searchParams.get("only_outlined") === "on" || searchParams.get("only_outlined") === "true";

  const pagination = useCursorPagination(PAGE_SIZE, String(onlyOutlined), "asc");
  const nextToken = pagination.cursor;

  const query = {
    only_outlined: onlyOutlined || undefined,
    next_token: nextToken,
    page_size: PAGE_SIZE,
    order: pagination.order,
  };

  const q = useQuery({
    queryKey: materialKeys.repeat(query),
    placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.GET("/api/v1/materials/repeat", { params: { query } })),
  });

  const celebrate = useCelebration();
  const overviewQ = useOverview();
  const repeatMut = useMutation({
    mutationFn: (materialId: string) =>
      unwrapEmpty(
        api.POST("/api/v1/materials/{material_id}/repeat", {
          params: { path: { material_id: materialId } },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: materialKeys.all });
      void celebrate("repeat");
    },
  });

  const onFilterSubmit = (e: React.SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const checked = fd.get("only_outlined") === "on";
    if (checked) {
      setSearchParams({ only_outlined: "on" });
    } else {
      setSearchParams({});
    }
  };

  if (q.isLoading) {
    return <p>Loading…</p>;
  }
  if (q.error) {
    return <PageLoadError pagination={pagination} error={q.error} />;
  }

  const rows = q.data?.repeating_queue ?? [];

  const repeatMenuItems = (repeat: (typeof rows)[number]): MenuItem[] => {
    if (repeat.notes_count === 0) {
      return [];
    }
    const openNotes: MenuItem = {
      label: `Open notes (${repeat.notes_count})`,
      action: () => {
        navigate(`/notes/?material_id=${encodeURIComponent(repeat.material_id)}`);
      },
    };
    if (repeat.cards_count === 0) {
      return [openNotes];
    }
    return [
      openNotes,
      {
        label: `Open cards (${repeat.cards_count})`,
        action: () => {
          navigate(`/cards/?material_id=${encodeURIComponent(repeat.material_id)}`);
        },
      },
    ];
  };

  // The count is of the whole queue: over a filtered list with no rows it would point nowhere.
  const headline = rows.length > 0 ? repeatHeadline(overviewQ.data?.repeat_due ?? 0) : null;

  return (
    <>
      <div className="form">
        <form action="#" method="get" onSubmit={onFilterSubmit}>
          <div className="outlined-checkbox">
            <input
              id="only_outlined"
              className="input"
              type="checkbox"
              name="only_outlined"
              defaultChecked={onlyOutlined}
            />
            <label htmlFor="only_outlined"> Only outlined </label>
          </div>
          <button type="submit" className="submit-button">
            Search
          </button>
        </form>
      </div>

      {headline ? <p className="page-hint page-hint--lead">{headline}</p> : null}
      <PageNav
        pagination={pagination}
        nextToken={q.data?.next_token}
        isBusy={q.isPlaceholderData}
      />
      {!rows.length ? (
        <NotFoundMaterials
          kind="repeating queue"
          action={{ text: "Nothing to repeat: read something new", to: "/materials/reading" }}
        />
      ) : (
        rows.map((repeat, idx) => {
          const il = itemsLabel(repeat.material_type);
          const isOutlined = repeat.is_outlined ? "Yes" : "No";
          const lastRepeated = repeat.last_repeated_at ? formatDate(repeat.last_repeated_at) : "No";
          const notesPath = `/notes?material_id=${repeat.material_id}`;
          return (
            // The title link is the control; a click anywhere else on the card is a mouse shortcut for it.
            // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
            <div
              key={repeat.material_id}
              className="repeat hover motion-rise-in"
              style={staggerStyle(idx)}
              id={repeat.material_id}
              onClick={(e) => {
                if (!isInteractiveTarget(e.target)) {
                  navigate(notesPath);
                }
              }}
              {...triggers(() => repeatMenuItems(repeat))}
            >
              {repeat.notes_count > 0 ? (
                <ActionsButton getItems={() => repeatMenuItems(repeat)} />
              ) : null}
              <p className="little-text">
                {pagination.offset + idx + 1} / {q.data?.total_count ?? 0}
              </p>
              <p>
                Title:{" "}
                <Link className="plain-link" to={notesPath} title="See the notes">
                  «{repeat.title}»
                </Link>
              </p>
              <p>
                {il}: {repeat.pages}
              </p>
              <p> Is outlined: {isOutlined} </p>
              <hr title="Analytics" />
              <p> Completed at: {repeat.completed_at ? formatDate(repeat.completed_at) : ""} </p>
              <p> Notes count: {repeat.notes_count} notes </p>
              <p> Cards count: {repeat.cards_count} cards </p>
              <p> Repeats count: {repeat.repeats_count} repeats </p>
              <p> Last repeated at: {lastRepeated} </p>
              <p> Priority: {repeat.priority_months.toFixed(1)} </p>
              <div className="repeat-btns">
                <form
                  className="repeat"
                  title="Repeat the material"
                  onSubmit={(e) => {
                    e.preventDefault();
                    repeatMut.mutate(repeat.material_id);
                  }}
                >
                  <button type="submit" className="submit-button" disabled={repeatMut.isPending}>
                    Repeat
                  </button>
                </form>
              </div>
              {repeatMut.error && repeatMut.variables === repeat.material_id ? (
                <p className="error" role="alert">
                  Repeat failed: {repeatMut.error.message}
                </p>
              ) : null}
            </div>
          );
        })
      )}
      <PageNav
        pagination={pagination}
        nextToken={q.data?.next_token}
        isBusy={q.isPlaceholderData}
      />
      <ScrollArrows />
    </>
  );
}
