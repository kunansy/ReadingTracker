import type { GetKnowledgeGrowthResponse } from "../../../../api/schema";
import { DataTable } from "../../../../charts/DataTable";
import { formatDay, formatFullDay, formatNumber, plural } from "../../../../charts/format";
import { LineChart } from "../../../../charts/LineChart";
import { useKnowledgeGrowth } from "../../../../system/queries";
import type { SlideProps } from "../slides";
import { SlideQuery, Stats, Takeaway } from "./SlideParts";

function growth(values: readonly number[]): number {
  return (values[values.length - 1] ?? 0) - (values[0] ?? 0);
}

/** Growth since the first day: against the whole base a new note would not move the line. */
function sinceStart(values: readonly number[]): number[] {
  const first = values[0] ?? 0;
  return values.map((value) => value - first);
}

function last(values: readonly number[]): number {
  return values[values.length - 1] ?? 0;
}

function GrowthChart({ data }: { data: GetKnowledgeGrowthResponse }) {
  const added = { notes: growth(data.notes), links: growth(data.links), cards: growth(data.cards) };
  const hasGrown = added.notes + added.links + added.cards > 0;

  return (
    <>
      <Takeaway>
        {hasGrown
          ? `+${plural(added.notes, "note")}, +${plural(added.links, "link")} and +${plural(added.cards, "card")} in the last ${data.dates.length} days.`
          : `Your knowledge base holds ${plural(last(data.notes), "note")}. The next one moves the line up.`}
      </Takeaway>

      <LineChart
        points={data.dates.map((date) => ({ label: formatDay(date), title: formatFullDay(date) }))}
        series={[
          { key: "notes", name: "Notes", slot: 1, values: sinceStart(data.notes) },
          { key: "links", name: "Linked notes", slot: 2, values: sinceStart(data.links) },
          { key: "cards", name: "Cards", slot: 3, values: sinceStart(data.cards) },
        ]}
        ariaLabel={`Notes, linked notes and cards added in the last ${data.dates.length} days`}
      />

      <Stats
        items={[
          { label: "Notes in total", value: formatNumber(last(data.notes)) },
          { label: "Linked notes in total", value: formatNumber(last(data.links)) },
          { label: "Cards in total", value: formatNumber(last(data.cards)) },
        ]}
      />

      <DataTable
        caption="Knowledge base in total"
        columns={["Date", "Notes", "Linked notes", "Cards"]}
        rows={data.dates.map((date, index) => [
          formatFullDay(date),
          data.notes[index] ?? 0,
          data.links[index] ?? 0,
          data.cards[index] ?? 0,
        ])}
      />
    </>
  );
}

export function KnowledgeGrowthSlide({ lastDays }: SlideProps) {
  const query = useKnowledgeGrowth(lastDays);
  return <SlideQuery query={query}>{(data) => <GrowthChart data={data} />}</SlideQuery>;
}
