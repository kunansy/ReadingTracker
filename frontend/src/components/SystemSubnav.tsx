import { NavLink } from "react-router-dom";

const links: { name: string; to: string; className: string }[] = [
  { name: "Analytics", to: ".", className: "system-nav" },
  { name: "Achievements", to: "achievements", className: "achievements-nav" },
  { name: "Backup", to: "backup", className: "backup-nav" },
  { name: "Restore", to: "restore", className: "restore-nav" },
  { name: "Settings", to: "settings", className: "settings-nav" },
];

export function SystemSubnav() {
  return (
    <nav className="subnavbar">
      {links.map(({ name, to, className }) => (
        <NavLink
          key={to}
          to={to}
          end
          className={({ isActive }) => `${className}${isActive ? " active" : ""}`.trim()}
        >
          {name}
        </NavLink>
      ))}
    </nav>
  );
}
