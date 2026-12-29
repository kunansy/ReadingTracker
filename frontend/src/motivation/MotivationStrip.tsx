import { useState } from "react";
import { Link } from "react-router-dom";

import type { GetOverviewResponse, Streak } from "../api/schema";
import { formatNumber, plural } from "../charts/format";
import { QueryStateFromResult } from "../components/QueryState";
import { CountUp } from "../motion/CountUp";
import { ProgressRing } from "../motion/ProgressRing";
import { StreakFlame } from "../motion/StreakFlame";
import { useOverview } from "../system/queries";
import { nextStep } from "./nextStep";
import { useAchievements } from "./queries";

const RING_SIZE_PX = 36;

function browserHour(): number {
  return new Date().getHours();
}

/** How many times `value` has changed since the first render: the key of a replayed animation. */
function useChangeCount(value: number): number {
  const [state, setState] = useState({ value, changes: 0 });
  if (state.value !== value) {
    setState({ value, changes: state.changes + 1 });
  }
  return state.changes;
}

interface StreakCounterProps {
  name: string;
  streak: Streak;
}

function StreakCounter({ name, streak }: StreakCounterProps) {
  const changes = useChangeCount(streak.current);
  return (
    <li
      className="motivation__streak"
      title={`${name} streak: ${plural(streak.current, "day")}, longest ${formatNumber(streak.longest)}`}
    >
      <span key={changes} className={changes > 0 ? "motion-pop" : undefined}>
        <StreakFlame isLit={streak.current > 0} />
      </span>
      <CountUp value={streak.current} className="motivation__count" />
      <span className="motivation__name">
        <span className="visually-hidden">days in a row: </span>
        {name}
      </span>
    </li>
  );
}

function goalLabel(overview: GetOverviewResponse): string {
  if (overview.pages_goal === 0) {
    return `${plural(overview.pages_today, "page")} today`;
  }
  return `Daily goal: ${formatNumber(overview.pages_today)} of ${plural(overview.pages_goal, "page")}`;
}

export function MotivationUnavailable() {
  return (
    <aside className="motivation" aria-label="Today">
      <p className="motivation__hint">
        <span className="motivation__step">Today's numbers could not be loaded.</span>
      </p>
    </aside>
  );
}

interface MotivationStripProps {
  /** The local hour of the reader; a streak is at risk only in the evening. */
  getHour?: () => number;
}

/** The numbers of today and the one step worth taking now, on every page. */
export function MotivationStrip({ getHour = browserHour }: MotivationStripProps) {
  const overviewQ = useOverview();
  const { data: achievements } = useAchievements();
  // The empty strip keeps its height, so the page does not jump when the numbers come.
  const placeholder = <aside className="motivation" aria-label="Today" aria-busy="true" />;

  return (
    <QueryStateFromResult
      query={overviewQ}
      loading={placeholder}
      empty={placeholder}
      keepDataOnError
      errorRenderer={() => <MotivationUnavailable />}
    >
      {(overview) => {
        const hint = nextStep(overview, achievements, getHour());
        const isNoteDone = overview.notes_today >= overview.notes_goal;

        return (
          <aside className="motivation" aria-label="Today">
            <div className="motivation__goal">
              <ProgressRing
                value={overview.pages_today}
                max={overview.pages_goal}
                label={goalLabel(overview)}
                size={RING_SIZE_PX}
              />
              <p className="motivation__pages" aria-hidden="true">
                <CountUp value={overview.pages_today} className="motivation__count" />
                {overview.pages_goal > 0 ? ` / ${formatNumber(overview.pages_goal)}` : ""}
                <span className="motivation__name"> pages</span>
              </p>
            </div>
            <p className={`motivation__note${isNoteDone ? " motivation__note--done" : ""}`}>
              <span aria-hidden="true">{isNoteDone ? "✓" : "○"}</span>{" "}
              {isNoteDone ? plural(overview.notes_today, "note") : "No note yet"}
            </p>
            <ul className="motivation__streaks" aria-label="Streaks">
              <StreakCounter name="reading" streak={overview.reading_streak} />
              <StreakCounter name="notes" streak={overview.notes_streak} />
              <StreakCounter name="repeat" streak={overview.repeat_streak} />
            </ul>
            <p className={`motivation__hint motivation__hint--${hint.tone}`} title={hint.text}>
              <span className="motivation__step">
                {hint.to ? <Link to={hint.to}>{hint.text}</Link> : hint.text}
              </span>
            </p>
          </aside>
        );
      }}
    </QueryStateFromResult>
  );
}
