import { use, useEffect } from "react";
import { Outlet, useNavigate } from "react-router-dom";

import { errorMessage } from "../api/client";
import { useSession } from "./queries";
import { RouterContext } from "./RouterContext";

/** A 401 may come before the page that asked is rendered: the login leads back to that page. */
function LeaveForLogin() {
  const router = use(RouterContext);
  const navigate = useNavigate();

  useEffect(() => {
    if (!router) {
      return;
    }
    const { location, navigation } = router.state;
    const { pathname, search } = navigation.location ?? location;
    void navigate("/login", { replace: true, state: { from: `${pathname}${search}` } });
  }, [router, navigate]);

  return null;
}

export function RequireAuth() {
  const session = useSession();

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
    return <LeaveForLogin />;
  }
  return <Outlet />;
}
