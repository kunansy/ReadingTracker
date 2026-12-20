import type { OutlineShare } from "../../../../api/schema";
import { DataTable } from "../../../../charts/DataTable";
import { formatNumber, plural } from "../../../../charts/format";
import { useOutlineShare } from "../../../../system/queries";
import { TYPE_PLURAL } from "../materialTypes";
import { SlideQuery, Takeaway } from "./SlideParts";

const PERCENT = 100;

function percent(share: OutlineShare): number {
  return share.total ? Math.round((share.outlined / share.total) * PERCENT) : 0;
}

function Shares({ items }: { items: readonly OutlineShare[] }) {
  const outlined = items.reduce((total, share) => total + share.outlined, 0);

  if (items.length === 0) {
    return <Takeaway>Finish a material and its outline share appears here.</Takeaway>;
  }

  return (
    <>
      <Takeaway>
        {outlined > 0
          ? `${plural(outlined, "material")} outlined so far. Each new outline moves a bar to the right.`
          : "The first outline starts the first bar."}
      </Takeaway>

      <ul className="shares" aria-label="Outlined share of completed materials, by type">
        {items.map((share) => (
          <li key={share.material_type} className="share">
            <span className="share__name">{TYPE_PLURAL[share.material_type]}</span>
            <span className="share__track" aria-hidden="true">
              <span className="share__fill" style={{ width: `${percent(share)}%` }} />
            </span>
            <span className="share__value">
              {formatNumber(share.outlined)} of {formatNumber(share.total)}
              <span className="share__percent">{percent(share)}%</span>
            </span>
          </li>
        ))}
      </ul>

      <DataTable
        caption="Outlined share of completed materials"
        columns={["Type", "Outlined", "Completed", "Share, %"]}
        rows={items.map((share) => [
          TYPE_PLURAL[share.material_type],
          share.outlined,
          share.total,
          percent(share),
        ])}
      />
    </>
  );
}

export function OutlineShareSlide() {
  const query = useOutlineShare();
  return <SlideQuery query={query}>{(data) => <Shares items={data.items} />}</SlideQuery>;
}
