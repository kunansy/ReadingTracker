import { Navigate, Outlet, useLocation } from "react-router-dom";

import { errorMessage } from "../api/client";
import { useSession } from "./queries";

export function RequireAuth() {
  const session = useSession();
  const location = useLocation();

  if (session.isPending) {
    return <p>Loading…</p>;
  }
  if (session.isError) {
    return (
      <p className="error" role="alert">
        {errorMessage(session.error)}
      </p>
    );
  }
  if (session.data === null) {
    return (
      <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />
    );
  }
  return <Outlet />;
}
