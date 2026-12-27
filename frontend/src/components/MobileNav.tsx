import { useEffect, useId, useRef } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { useResettableState } from "../hooks/useResettableState";
import { LogoutButton } from "../auth/LogoutButton";
import { PRIMARY_LINKS } from "./primaryLinks";

export function MobileNav() {
  const menuId = useId();
  const toggleRef = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();
  const [open, setOpen] = useResettableState(false, pathname);

  useEffect(() => {
    if (!open) {
      return;
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        toggleRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, setOpen]);

  return (
    <nav className="mobileNav" aria-label="Main navigation">
      <div className="mobileNav__bar">
        <div className="mobileNav__brand">Reading tracker</div>
        <button
          ref={toggleRef}
          type="button"
          className="mobileNav__toggle"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          aria-controls={menuId}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="mobileNav__icon" aria-hidden="true" />
        </button>
      </div>

      <div id={menuId} className={`mobileNav__menu ${open ? "mobileNav__menu--open" : ""}`.trim()}>
        {PRIMARY_LINKS.map(({ label, to }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) => `mobileNav__link${isActive ? " active" : ""}`}
            onClick={() => setOpen(false)}
          >
            {label}
          </NavLink>
        ))}
        <LogoutButton className="mobileNav__link mobileNav__logout" />
      </div>
    </nav>
  );
}
