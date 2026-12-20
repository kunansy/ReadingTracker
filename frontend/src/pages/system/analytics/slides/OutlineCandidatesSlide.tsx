import { Link } from "react-router-dom";

import type { OutlineCandidate } from "../../../../api/schema";
import { formatFullDay, plural } from "../../../../charts/format";
import { useOutlineCandidates } from "../../../../system/queries";
import { SlideQuery, Takeaway } from "./SlideParts";

function Candidates({ items }: { items: readonly OutlineCandidate[] }) {
  const started = items.filter((item) => item.notes_count > 0).length;

  if (items.length === 0) {
    return (
      <Takeaway>Every finished material is outlined. The next one you finish lands here.</Takeaway>
    );
  }

  return (
    <>
      <Takeaway>
        {started > 0
          ? `${plural(started, "material")} here already ${started === 1 ? "has" : "have"} notes: an outline is one step away.`
          : "Fresh from the shelf: one note is enough to start an outline."}
      </Takeaway>

      <ol className="candidates">
        {items.map((item) => (
          <li key={item.material_id} className="candidate">
            <div className="candidate__text">
              <Link className="candidate__title" to={`/materials/completed/${item.material_id}`}>
                {item.title}
              </Link>
              <p className="candidate__meta">
                {item.notes_count > 0 ? plural(item.notes_count, "note") : "No notes yet"} ·
                finished {formatFullDay(item.completed_at)}
              </p>
            </div>
            <Link className="candidate__action" to={`/notes/add?material_id=${item.material_id}`}>
              Add a note
            </Link>
          </li>
        ))}
      </ol>
    </>
  );
}

export function OutlineCandidatesSlide() {
  const query = useOutlineCandidates();
  return <SlideQuery query={query}>{(data) => <Candidates items={data.items} />}</SlideQuery>;
}
