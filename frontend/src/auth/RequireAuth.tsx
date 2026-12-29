import { use, useEffect } from "react";
import { Outlet, useNavigate } from "react-router-dom";

import { errorMessage } from "../api/client";
import { QueryStateFromResult } from "../components/QueryState";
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

  return (
    <QueryStateFromResult
      query={session}
      empty={<p>Loading…</p>}
      errorRenderer={(err) => (
        <p className="error" role="alert">
          {errorMessage(err)}
        </p>
      )}
    >
      {(user) => (user === null ? <LeaveForLogin /> : <Outlet />)}
    </QueryStateFromResult>
  );
}
