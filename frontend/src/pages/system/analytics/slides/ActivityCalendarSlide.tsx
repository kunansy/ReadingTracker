import type { GetActivityCalendarResponse } from "../../../../api/schema";
import { DataTable } from "../../../../charts/DataTable";
import { formatFullDay, plural } from "../../../../charts/format";
import { Heatmap } from "../../../../charts/Heatmap";
import { useActivityCalendar } from "../../../../system/queries";
import { SlideQuery, Takeaway } from "./SlideParts";

function Calendar({ calendar }: { calendar: GetActivityCalendarResponse }) {
  const readingDays = calendar.days.filter((day) => day.pages > 0).length;
  const noteDays = calendar.days.filter((day) => day.notes > 0).length;

  return (
    <>
      <Takeaway>
        {readingDays + noteDays > 0
          ? `${plural(readingDays, "day")} of reading and ${plural(noteDays, "day")} with notes in the last year.`
          : "Every day you read or write a note colours a square here."}
      </Takeaway>

      <Heatmap
        start={calendar.start}
        stop={calendar.stop}
        days={calendar.days}
        ariaLabel="Pages read and notes written by day, last year"
      />

      <DataTable
        caption="Days with reading or notes"
        columns={["Date", "Pages", "Notes"]}
        rows={calendar.days.map((day) => [formatFullDay(day.date), day.pages, day.notes])}
      />
    </>
  );
}

export function ActivityCalendarSlide() {
  const query = useActivityCalendar();
  return <SlideQuery query={query}>{(calendar) => <Calendar calendar={calendar} />}</SlideQuery>;
}
