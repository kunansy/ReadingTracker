import { Outlet } from "react-router-dom";

import { LogoutButton } from "../auth/LogoutButton";
import { MobileNav } from "./MobileNav";
import { MaterialsSubnav } from "./MaterialsSubnav";

export function MaterialsLayout() {
  return (
    <>
      <header>
        <MobileNav />
        <nav className="navbar" id="head">
          <a href="/materials"> Materials </a>
          <a href="/reading_logs"> Reading log </a>
          <a href="/notes"> Notes </a>
          <a href="/cards"> Cards </a>
          <a href="/system"> System </a>
          <LogoutButton className="navbar__logout" />
        </nav>
        <MaterialsSubnav />
      </header>
      <main>
        <div id="loader" />
        <Outlet />
      </main>
      <footer id="footer" />
    </>
  );
}
