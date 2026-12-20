import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

import { Carousel } from "./Carousel";
import { Overview } from "./Overview";
import { findSlide, GROUPS } from "./slides";

const PERIODS = [
  { days: 7, label: "Week" },
  { days: 30, label: "Month" },
  { days: 90, label: "Quarter" },
  { days: 365, label: "Year" },
] as const;
const DEFAULT_PERIOD = 30;
const MAX_PERIOD = 3650;
const CHARTS_ID = "analytics-charts";

function parsePeriod(raw: string | null): number {
  const days = Number(raw);
  return Number.isInteger(days) && days >= 1 && days <= MAX_PERIOD ? days : DEFAULT_PERIOD;
}

export function AnalyticsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { group, slide } = findSlide(searchParams.get("chart"));
  const lastDays = parsePeriod(searchParams.get("last_days"));

  const setParam = useCallback(
    (name: string, value: string) => {
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.set(name, value);
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );
  const openChart = useCallback((id: string) => setParam("chart", id), [setParam]);

  return (
    <div className="analytics">
      <Overview chartsId={CHARTS_ID} />

      <div id={CHARTS_ID} className="analytics__controls">
        <div className="segmented" role="group" aria-label="Charts about">
          {GROUPS.map((candidate) => (
            <button
              key={candidate.id}
              type="button"
              className="segmented__option"
              aria-pressed={candidate.id === group.id}
              onClick={() => {
                const first = candidate.slides[0];
                if (first) openChart(first.id);
              }}
            >
              {candidate.title}
            </button>
          ))}
        </div>

        {slide.usesPeriod ? (
          <div className="segmented" role="group" aria-label="Period">
            {PERIODS.map(({ days, label }) => (
              <button
                key={days}
                type="button"
                className="segmented__option"
                aria-pressed={days === lastDays}
                onClick={() => setParam("last_days", String(days))}
              >
                {label}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <Carousel
        key={group.id}
        label={group.title}
        slides={group.slides}
        activeId={slide.id}
        onChange={openChart}
      >
        {() => <slide.Content lastDays={lastDays} />}
      </Carousel>
    </div>
  );
}
