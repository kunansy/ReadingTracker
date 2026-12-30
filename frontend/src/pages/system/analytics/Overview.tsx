import { memo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { errorMessage } from "../../../api/client";
import type { GetOverviewResponse } from "../../../api/schema";
import { formatFullDay, formatMonth, formatNumber, plural } from "../../../charts/format";
import { QueryStateFromResult } from "../../../components/QueryState";
import { itemsLabelLower } from "../../../materials/format";
import { nearestMilestone, notesStep } from "../../../motivation/nextStep";
import { useAchievements } from "../../../motivation/queries";
import { useOverview, useSystemSummary } from "../../../system/queries";
import { MATERIAL_TYPES, TYPE_PLURAL } from "./materialTypes";

function streakNote(longest: number): string {
  return `longest: ${plural(longest, "day")}`;
}

function notesMonth(overview: GetOverviewResponse): string | null {
  const best = overview.best_notes_month;
  if (!best) {
    return null;
  }
  if (overview.notes_this_month >= best.amount) {
    return `This is your best month for notes: ${formatNumber(overview.notes_this_month)}.`;
  }
  return `${plural(overview.notes_this_month, "note")} this month. Your best so far: ${formatNumber(best.amount)} in ${formatMonth(best.month)}.`;
}

function AllTimeTotals() {
  const [isOpen, setIsOpen] = useState(false);
  const query = useSystemSummary({ enabled: isOpen });

  return (
    <details className="totals" onToggle={(event) => setIsOpen(event.currentTarget.open)}>
      <summary>All-time totals</summary>
      <QueryStateFromResult
        query={query}
        loading={<p role="status">Loading the totals…</p>}
        errorRenderer={(err) => (
          <p className="error" role="alert">
            Could not load the totals: {errorMessage(err)}
          </p>
        )}
      >
        {(data) => {
          const stat = data.tracker_statistics;
          if (!stat) {
            return <p>The reading log is empty: the first session starts it.</p>;
          }
          return (
            <dl className="totals__list">
              <div>
                <dt>Tracking since</dt>
                <dd>
                  {formatFullDay(stat.started_at)} ({stat.duration_period})
                </dd>
              </div>
              <div>
                <dt>Active days</dt>
                <dd>{formatNumber(stat.active_days)}</dd>
              </div>
              <div>
                <dt>Materials completed</dt>
                <dd>{formatNumber(stat.total_materials_completed)}</dd>
              </div>
              {MATERIAL_TYPES.filter((type) => stat.pages_read[type]).map((type) => (
                <div key={type}>
                  <dt>{TYPE_PLURAL[type]}</dt>
                  <dd>
                    {formatNumber(stat.pages_read[type] ?? 0)} {itemsLabelLower(type)}
                    {stat.materials_completed[type]
                      ? `, ${formatNumber(stat.materials_completed[type])} completed`
                      : ""}
                  </dd>
                </div>
              ))}
              {stat.max_log_record ? (
                <div>
                  <dt>Best day</dt>
                  <dd>
                    {formatNumber(stat.max_log_record.count)} on{" "}
                    {formatFullDay(stat.max_log_record.date)}, «{stat.max_log_record.material_title}
                    »
                  </dd>
                </div>
              ) : null}
            </dl>
          );
        }}
      </QueryStateFromResult>
    </details>
  );
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="tile">
      <p className="tile__label">{label}</p>
      <p className="tile__value">{value}</p>
      {note ? <p className="tile__note">{note}</p> : null}
    </div>
  );
}

interface OverviewProps {
  /** Id of the element holding the charts, which a link from the overview scrolls to. */
  chartsId: string;
}

/** The only part of the overview that follows the address: it keeps the rest of it in its link. */
function CandidatesLink({ chartsId }: OverviewProps) {
  const [searchParams] = useSearchParams();
  const candidates = new URLSearchParams(searchParams);
  candidates.set("chart", "almost-outlined");

  return (
    <Link
      to={`?${candidates.toString()}`}
      replace
      onClick={() => document.getElementById(chartsId)?.scrollIntoView({ block: "start" })}
    >
      See them
    </Link>
  );
}

function OverviewBody({ overview, chartsId }: OverviewProps & { overview: GetOverviewResponse }) {
  const monthNote = notesMonth(overview);
  const achievementsQ = useAchievements();
  const milestone = achievementsQ.data ? nearestMilestone(achievementsQ.data) : null;

  return (
    <>
      <div className="tiles">
        <Tile
          label="Reading streak"
          value={plural(overview.reading_streak.current, "day")}
          note={streakNote(overview.reading_streak.longest)}
        />
        <Tile
          label="Notes streak"
          value={plural(overview.notes_streak.current, "day")}
          note={streakNote(overview.notes_streak.longest)}
        />
        <Tile
          label="Today"
          value={plural(overview.pages_today, "page")}
          note={plural(overview.notes_today, "note")}
        />
        <Tile
          label="This month"
          value={plural(overview.pages_this_month, "page")}
          note={plural(overview.notes_this_month, "note")}
        />
      </div>

      <ul className="steps" aria-label="Next steps">
        <li>{notesStep(overview)}</li>
        {overview.outline_ready > 0 ? (
          <li>
            {plural(overview.outline_ready, "finished material")} already{" "}
            {overview.outline_ready === 1 ? "has" : "have"} notes: an outline is one step away.{" "}
            <CandidatesLink chartsId={chartsId} />
          </li>
        ) : null}
        {monthNote ? <li>{monthNote}</li> : null}
        {milestone ? (
          <li>
            Next milestone: {milestone.label}, {formatNumber(milestone.left)} to go.{" "}
            <Link to="/system/achievements">All achievements</Link>
          </li>
        ) : null}
        {overview.projected_pages > 0 ? (
          <li>
            At your usual pace: about {plural(overview.projected_pages, "more page")} by the end of
            the month.
          </li>
        ) : null}
      </ul>

      <p className="overview__totals">
        {plural(overview.total_pages, "page")} read, {plural(overview.total_notes, "note")} written,{" "}
        {plural(overview.active_days, "day")} of reading so far.
      </p>
    </>
  );
}

// Memoized: the page renders again on every change of the address, the overview does not depend on.
export const Overview = memo(function Overview({ chartsId }: OverviewProps) {
  const query = useOverview();

  return (
    <section className="overview" aria-labelledby="overview-header">
      <h2 id="overview-header" className="overview__header">
        Your reading
      </h2>
      <QueryStateFromResult
        query={query}
        loading={<p role="status">Loading the overview…</p>}
        errorRenderer={(err) => (
          <p className="error" role="alert">
            Could not load the overview: {errorMessage(err)}
          </p>
        )}
      >
        {(overview) => <OverviewBody overview={overview} chartsId={chartsId} />}
      </QueryStateFromResult>
      <AllTimeTotals />
    </section>
  );
});
