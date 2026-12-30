import { useEffect } from "react";

import { ApiError, errorMessage } from "../../api/client";
import type { LadderItem, PeriodItem } from "../../api/schema";
import { formatDay, formatFullDay, formatMonth, formatNumber, plural } from "../../charts/format";
import { QueryStateFromResult } from "../../components/QueryState";
import { achievementLabel, KIND_TITLES, KIND_UNITS } from "../../motivation/achievementLabels";
import { ProgressBar } from "../../motivation/ProgressBar";
import { useAchievements, useAwardAchievements } from "../../motivation/queries";

import "../../styles/system/achievements.css";

const FORBIDDEN = 403;

const STREAK_KINDS: ReadonlySet<LadderItem["kind"]> = new Set([
  "reading_streak",
  "notes_streak",
  "repeat_streak",
]);
const RECORD_KINDS: ReadonlySet<LadderItem["kind"]> = new Set(["best_day_pages", "best_day_notes"]);

function ladderProgress(ladder: LadderItem): string {
  const unit = KIND_UNITS[ladder.kind];
  if (RECORD_KINDS.has(ladder.kind)) {
    return `Today: ${plural(ladder.value, unit)}.`;
  }
  if (STREAK_KINDS.has(ladder.kind)) {
    return `Now ${plural(ladder.value, unit)} in a row, next at ${formatNumber(ladder.next_threshold)}.`;
  }
  return `${formatNumber(ladder.value)} of ${plural(ladder.next_threshold, unit)}.`;
}

function LadderCard({ ladder }: { ladder: LadderItem }) {
  const title = KIND_TITLES[ladder.kind];
  const isEarned = ladder.last_threshold !== null;
  return (
    <li className={`milestone${isEarned ? "" : " milestone--locked"}`}>
      <p className="milestone__title">{title}</p>
      <p className="milestone__level">
        {ladder.last_threshold === null
          ? "Not earned yet"
          : achievementLabel(ladder.kind, ladder.last_threshold)}
      </p>
      <p className="milestone__note">
        {ladder.last_earned_at === null
          ? "The first one is ahead."
          : `${plural(ladder.level, "level")}, the last on ${formatFullDay(ladder.last_earned_at)}.`}
      </p>
      <ProgressBar
        value={ladder.value}
        max={ladder.next_threshold}
        label={`${title}: progress to the next level`}
        valueText={ladderProgress(ladder)}
      />
      <p className="milestone__progress">{ladderProgress(ladder)}</p>
    </li>
  );
}

function PeriodRow({ period }: { period: PeriodItem }) {
  const title = KIND_TITLES[period.kind];
  const unit = KIND_UNITS[period.kind];
  const next = period.thresholds.find((item) => item.earned_at === null);
  const last = period.thresholds.at(-1);
  const max = next?.threshold ?? last?.threshold ?? 0;
  const progress = next
    ? `${formatNumber(period.value)} of ${plural(next.threshold, unit)}.`
    : `${plural(period.value, unit)}: every level earned.`;

  return (
    <li className="period">
      <p className="period__title">{title}</p>
      <ProgressBar
        value={period.value}
        max={max}
        label={`${title}: progress to the next level`}
        valueText={progress}
        isComplete={!next}
      />
      <p className="period__progress">{progress}</p>
      <ul className="period__levels" aria-label={`${title}: levels`}>
        {period.thresholds.map((item) => (
          <li
            key={item.threshold}
            className={`period__level${item.earned_at ? " period__level--earned" : ""}`}
          >
            {formatNumber(item.threshold)}
            <span className="visually-hidden">{item.earned_at ? ", earned" : ", not earned"}</span>
          </li>
        ))}
      </ul>
    </li>
  );
}

function PeriodSection({
  id,
  title,
  periods,
}: {
  id: string;
  title: string;
  periods: PeriodItem[];
}) {
  return (
    <section className="achievements__section" aria-labelledby={id}>
      <h3 id={id} className="achievements__subtitle">
        {title}
      </h3>
      <ul className="periods">
        {periods.map((period) => (
          <PeriodRow key={period.kind} period={period} />
        ))}
      </ul>
    </section>
  );
}

/** A read-only user may not store achievements: for them it is not a failure. */
function isForbidden(error: Error): boolean {
  return error instanceof ApiError && error.status === FORBIDDEN;
}

export function AchievementsPage() {
  const query = useAchievements();
  // An award that failed after an action is repeated here, and its failure is shown.
  const { mutate: award, error: awardError } = useAwardAchievements();
  useEffect(() => {
    award();
  }, [award]);

  return (
    <QueryStateFromResult
      query={query}
      keepDataOnError
      loading={<p role="status">Loading the achievements…</p>}
      errorRenderer={(err) => (
        <p className="error" role="alert">
          Could not load the achievements: {errorMessage(err)}
        </p>
      )}
    >
      {({ ladders, periods }) => {
        const weekly = periods.filter((period) => period.kind.startsWith("week_"));
        const monthly = periods.filter((period) => period.kind.startsWith("month_"));
        const weekStart = weekly[0]?.period;
        const monthStart = monthly[0]?.period;

        return (
          <div className="achievements">
            <h2 className="achievements__header">Achievements</h2>
            {awardError && !isForbidden(awardError) ? (
              <p className="error" role="alert">
                The achievements could not be updated: {awardError.message}
              </p>
            ) : null}
            {weekStart ? (
              <PeriodSection
                id="achievements-week"
                title={`This week, from ${formatDay(weekStart)}`}
                periods={weekly}
              />
            ) : null}
            {monthStart ? (
              <PeriodSection
                id="achievements-month"
                title={formatMonth(monthStart)}
                periods={monthly}
              />
            ) : null}
            <section className="achievements__section" aria-labelledby="achievements-milestones">
              <h3 id="achievements-milestones" className="achievements__subtitle">
                Milestones
              </h3>
              <ul className="milestones">
                {ladders.map((ladder) => (
                  <LadderCard key={ladder.kind} ladder={ladder} />
                ))}
              </ul>
            </section>
          </div>
        );
      }}
    </QueryStateFromResult>
  );
}
