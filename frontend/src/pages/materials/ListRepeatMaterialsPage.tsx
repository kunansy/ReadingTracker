import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { isInteractiveTarget } from "../../utils/isInteractiveTarget";

import { api, errorMessage, PAGE_SIZE, unwrapEmpty } from "../../api/client";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { ActionsButton } from "../../components/ActionsButton";
import { QueryStateFromResult } from "../../components/QueryState";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel } from "../../materials/format";
import { ScrollArrows } from "../../components/ScrollArrows";
import { PageNav } from "../../components/PageNav";
import { PageLoadError } from "../../components/PageLoadError";
import { useCursorPagination } from "../../hooks/useCursorPagination";
import { materialKeys, repeatListOptions } from "../../materials/queries";
import { readOnlyOutlined } from "../../materials/search";
import { formatDate } from "../../utils/formatDate";
import { staggerStyle } from "../../motion/stagger";
import { useCelebration } from "../../motivation/useCelebration";
import { MaterialCardFooter } from "./card/MaterialCardFooter";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";
import { repeatHeadline } from "../../motivation/pageHints";
import { useOverview } from "../../system/queries";

import "../../styles/materials/card.css";
import "../../styles/materials/completed.css";

export function ListRepeatMaterialsPage() {
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const { triggers } = useContextMenu();

  const onlyOutlined = readOnlyOutlined(searchParams);

  const pagination = useCursorPagination(PAGE_SIZE, String(onlyOutlined), "asc");

  const q = useQuery({
    ...repeatListOptions(onlyOutlined, pagination.cursor, pagination.order),
    placeholderData: keepPreviousData,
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

  return (
    <QueryStateFromResult
      query={q}
      errorRenderer={(err) => <PageLoadError pagination={pagination} error={err} />}
    >
      {(data) => {
        const rows = data.repeating_queue;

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
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />
            {!rows.length ? (
              <NotFoundMaterials
                kind="repeating queue"
                action={{ text: "Nothing to repeat: read something new", to: "/materials/reading" }}
              />
            ) : (
              rows.map((repeat, idx) => {
                const notesPath = `/notes?material_id=${repeat.material_id}`;
                let badge: string | undefined;
                if (repeat.is_outlined) {
                  badge = "Outlined";
                }
                let completedAt = "n/a";
                if (repeat.completed_at) {
                  completedAt = formatDate(repeat.completed_at, "UTC");
                }
                let lastRepeated = "No";
                if (repeat.last_repeated_at) {
                  lastRepeated = formatDate(repeat.last_repeated_at);
                }
                return (
                  // The title link is the control; a click anywhere else on the card is a mouse shortcut for it.
                  // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
                  <div
                    key={repeat.material_id}
                    className="repeat material-card hover motion-rise-in"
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
                    <MaterialCardHeader
                      type={repeat.material_type}
                      title={
                        <Link className="plain-link" to={notesPath} title="See the notes">
                          {repeat.title}
                        </Link>
                      }
                      position={{
                        index: pagination.offset + idx + 1,
                        total: data.total_count,
                      }}
                      badge={badge}
                    />
                    <MaterialFacts
                      facts={[
                        { label: itemsLabel(repeat.material_type), value: repeat.pages },
                        { label: "Completed", value: completedAt },
                        { label: "Notes", value: repeat.notes_count },
                        { label: "Cards", value: repeat.cards_count },
                        { label: "Repeats", value: repeat.repeats_count },
                        { label: "Last repeated", value: lastRepeated },
                        { label: "Priority", value: repeat.priority_months.toFixed(1) },
                      ]}
                    />
                    <MaterialCardFooter>
                      <form
                        className="repeat"
                        title="Repeat the material"
                        onSubmit={(e) => {
                          e.preventDefault();
                          repeatMut.mutate(repeat.material_id);
                        }}
                      >
                        <button
                          type="submit"
                          className="submit-button"
                          disabled={repeatMut.isPending}
                        >
                          Repeat
                        </button>
                      </form>
                    </MaterialCardFooter>
                    {repeatMut.error && repeatMut.variables === repeat.material_id ? (
                      <p className="error" role="alert">
                        Repeat failed: {errorMessage(repeatMut.error)}
                      </p>
                    ) : null}
                  </div>
                );
              })
            )}
            <PageNav
              pagination={pagination}
              nextToken={data.next_token}
              isBusy={q.isPlaceholderData}
            />
            <ScrollArrows />
          </>
        );
      }}
    </QueryStateFromResult>
  );
}
