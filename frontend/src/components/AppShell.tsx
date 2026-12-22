import { type ReactNode, Suspense } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { LogoutButton } from "../auth/LogoutButton";
import { usePageEnterPhase } from "../motion/usePageEnterPhase";
import { MotivationStrip } from "../motivation/MotivationStrip";
import { ErrorBoundary } from "./ErrorBoundary";
import { MobileNav } from "./MobileNav";
import { PRIMARY_LINKS } from "./primaryLinks";

interface AppShellProps {
  subnav: ReactNode;
}

export function AppShell({ subnav }: AppShellProps) {
  const { pathname, search } = useLocation();
  const pageEnterPhase = usePageEnterPhase(pathname);
  return (
    <>
      <header>
        <MobileNav />
        <nav className="navbar" id="head" aria-label="Main navigation">
          {PRIMARY_LINKS.map(({ label, to }) => (
            <NavLink key={to} to={to}>
              {label}
            </NavLink>
          ))}
          <LogoutButton className="navbar__logout" />
        </nav>
        {subnav}
      </header>
      <MotivationStrip />
      <main data-page-enter={pageEnterPhase}>
        <ErrorBoundary resetKey={pathname + search}>
          <Suspense fallback={<p>Loading…</p>}>
            <Outlet />
          </Suspense>
        </ErrorBoundary>
      </main>
      <footer id="footer" />
    </>
  );
}
