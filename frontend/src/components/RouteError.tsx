import { useRouteError } from "react-router-dom";

import { errorMessage } from "../api/client";
import { reloadWindow } from "../utils/reloadWindow";
import { PageError } from "./PageError";

interface RouteErrorProps {
  reload?: () => void;
}

/** Stands in for the whole application when a part outside the boundaries of the shell fails. */
export function RouteError({ reload = reloadWindow }: RouteErrorProps) {
  const error = useRouteError();
  return (
    <main>
      <PageError message={errorMessage(error)} onRetry={reload} />
    </main>
  );
}
