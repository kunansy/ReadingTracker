import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";

import { LogoutButton } from "../auth/LogoutButton";
import { MobileNav } from "./MobileNav";
import { PRIMARY_LINKS } from "./primaryLinks";

interface AppShellProps {
  subnav: ReactNode;
}

export function AppShell({ subnav }: AppShellProps) {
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
      <main>
        <div id="loader" />
        <Outlet />
      </main>
      <footer id="footer" />
    </>
  );
}
