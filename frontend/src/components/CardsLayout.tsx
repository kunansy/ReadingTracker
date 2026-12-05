import { Outlet } from "react-router-dom";

import { LogoutButton } from "../auth/LogoutButton";
import { MobileNav } from "./MobileNav";
import { CardsSubnav } from "../components/CardsSubnav.tsx";

export function CardsLayout() {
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
        <CardsSubnav />
      </header>
      <main>
        <div id="loader" />
        <Outlet />
      </main>
      <footer id="footer" />
    </>
  );
}
