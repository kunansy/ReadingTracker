export interface PrimaryLink {
  label: string;
  to: string;
}

export const PRIMARY_LINKS: readonly PrimaryLink[] = [
  { label: "Materials", to: "/materials" },
  { label: "Reading log", to: "/reading_logs" },
  { label: "Notes", to: "/notes" },
  { label: "Cards", to: "/cards" },
  { label: "System", to: "/system" },
];
