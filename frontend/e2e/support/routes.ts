import { mockUuid } from "./mockApi";

export type AppRoute = { name: string; path: string };

const MATERIAL_ID = mockUuid("material", 0);
const NOTE_ID = mockUuid("note", 0);

export const APP_ROUTES: readonly AppRoute[] = [
  { name: "login", path: "/login" },
  { name: "materials-queue", path: "/materials/queue" },
  { name: "materials-reading", path: "/materials/reading" },
  { name: "materials-completed", path: "/materials/completed" },
  { name: "materials-completed-one", path: `/materials/completed/${MATERIAL_ID}` },
  { name: "materials-repeat", path: "/materials/repeat" },
  { name: "materials-rereading", path: "/materials/rereading" },
  { name: "materials-add", path: "/materials/add" },
  { name: "materials-update", path: `/materials/update?material_id=${MATERIAL_ID}` },
  { name: "notes-search", path: "/notes" },
  { name: "notes-search-material", path: `/notes?material_id=${MATERIAL_ID}` },
  { name: "notes-search-ranked", path: "/notes?query=replication&mode=hybrid" },
  { name: "notes-add", path: "/notes/add" },
  { name: "notes-graph", path: "/notes/graph" },
  { name: "notes-one", path: `/notes/${NOTE_ID}` },
  { name: "notes-update", path: `/notes/${NOTE_ID}/update` },
  { name: "reading-logs", path: "/reading_logs" },
  { name: "reading-logs-add", path: "/reading_logs/add" },
  { name: "cards", path: "/cards" },
  { name: "cards-add", path: `/cards/add?note_id=${NOTE_ID}&material_id=${MATERIAL_ID}` },
  { name: "system", path: "/system" },
  { name: "system-total-read", path: "/system?chart=total-read&last_days=90" },
  { name: "system-reading-progress", path: "/system?chart=reading-progress" },
  { name: "system-activity-calendar", path: "/system?chart=activity-calendar" },
  { name: "system-notes", path: "/system?chart=notes&last_days=365" },
  { name: "system-knowledge-growth", path: "/system?chart=knowledge-growth" },
  { name: "system-note-density", path: "/system?chart=note-density" },
  { name: "system-almost-outlined", path: "/system?chart=almost-outlined" },
  { name: "system-outline-share", path: "/system?chart=outline-share" },
  { name: "system-achievements", path: "/system/achievements" },
  { name: "system-backup", path: "/system/backup" },
  { name: "system-restore", path: "/system/restore" },
  { name: "system-settings", path: "/system/settings" },
  { name: "not-found", path: "/no-such-page" },
];
