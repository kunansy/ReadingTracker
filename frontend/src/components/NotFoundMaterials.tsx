import { Link } from "react-router-dom";

interface Props {
  kind: string;
  /** The way out of the empty list: where the missing items come from. */
  action?: { text: string; to: string };
}

export function NotFoundMaterials({ kind, action }: Props) {
  return (
    <div className="not-found">
      <p className="message"> No {kind} found </p>
      {action ? (
        <p className="not-found__action">
          <Link to={action.to}>{action.text}</Link>
        </p>
      ) : null}
    </div>
  );
}
