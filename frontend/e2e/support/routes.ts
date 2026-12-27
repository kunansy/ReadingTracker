import { expect, type Page } from "@playwright/test";

import { GRAPH_MATERIAL_ID } from "./graphMocks";
import { mockUuid } from "./mockApi";

type AppRoute = {
  path: string;
  /** What the page shows last: once every one of these is visible, the page has all its data. */
  ready: readonly string[];
};

const MATERIAL_ID = mockUuid("material", 0);
const NOTE_ID = mockUuid("note", 0);
const GRAPH = '.note-graph__canvas[data-drawn="true"]';

const TODAY = ".motivation__goal";
const CARD = ".material-card__title";
const READING_PROGRESS = "main >> text=pages left";
const NOTE = ".note-content strong";
const SLIDE = '.slide__body[aria-busy="false"]';

const ROUTES = {
  // The mock has a session, so the login page leads on to the materials.
  login: { path: "/login", ready: [READING_PROGRESS] },
  "materials-queue": { path: "/materials/queue", ready: [CARD, "text=Forecast"] },
  "materials-reading": { path: "/materials/reading", ready: [READING_PROGRESS] },
  "materials-completed": { path: "/materials/completed", ready: [CARD] },
  "materials-completed-one": {
    path: `/materials/completed/${MATERIAL_ID}`,
    ready: [CARD, "text=Total duration"],
  },
  "materials-repeat": { path: "/materials/repeat", ready: [CARD] },
  "materials-rereading": { path: "/materials/rereading", ready: [CARD] },
  "materials-add": { path: "/materials/add", ready: ["text=Add a material"] },
  "materials-update": {
    path: `/materials/update?material_id=${MATERIAL_ID}`,
    ready: ["text=Update a material"],
  },
  "notes-search": { path: "/notes", ready: [NOTE, "h3 a.plain-link"] },
  "notes-search-material": {
    path: `/notes?material_id=${MATERIAL_ID}`,
    ready: [NOTE, ".chapters-nav"],
  },
  "notes-search-ranked": {
    path: "/notes?query=replication&mode=hybrid",
    ready: [NOTE, ".rank-badge"],
  },
  "notes-add": {
    path: "/notes/add",
    ready: ["text=This note starts a new notes streak."],
  },
  "notes-graph": { path: "/notes/graph", ready: [GRAPH] },
  "notes-graph-material": {
    path: `/notes/graph?material_id=${GRAPH_MATERIAL_ID}`,
    ready: [GRAPH],
  },
  "notes-one": {
    path: `/notes/${NOTE_ID}`,
    ready: ["text=Material title", ".note-strip strong", "text=Notes sharing tags", GRAPH],
  },
  "notes-update": {
    path: `/notes/${NOTE_ID}/update`,
    ready: [".note-strip strong", "text=Notes sharing tags"],
  },
  "reading-logs": { path: "/reading_logs", ready: [".record"] },
  "reading-logs-add": { path: "/reading_logs/add", ready: ["text=Reread: 12 of 12"] },
  cards: { path: "/cards", ready: [".card strong"] },
  "cards-add": {
    path: `/cards/add?note_id=${NOTE_ID}&material_id=${MATERIAL_ID}`,
    ready: [NOTE, "text=Chosen"],
  },
  system: { path: "/system", ready: [SLIDE] },
  "system-total-read": { path: "/system?chart=total-read&last_days=90", ready: [SLIDE] },
  "system-reading-progress": { path: "/system?chart=reading-progress", ready: [SLIDE] },
  "system-activity-calendar": { path: "/system?chart=activity-calendar", ready: [SLIDE] },
  "system-notes": { path: "/system?chart=notes&last_days=365", ready: [SLIDE] },
  "system-knowledge-growth": { path: "/system?chart=knowledge-growth", ready: [SLIDE] },
  "system-note-density": { path: "/system?chart=note-density", ready: [SLIDE] },
  "system-almost-outlined": { path: "/system?chart=almost-outlined", ready: [SLIDE] },
  "system-outline-share": { path: "/system?chart=outline-share", ready: [SLIDE] },
  "system-achievements": { path: "/system/achievements", ready: [".milestone"] },
  "system-backup": { path: "/system/backup", ready: ["text=Create a backup"] },
  "system-restore": { path: "/system/restore", ready: ["main button"] },
  "system-settings": { path: "/system/settings", ready: [".theme-switch"] },
  "not-found": { path: "/no-such-page", ready: ["text=Page not found"] },
} satisfies Record<string, AppRoute>;

export type RouteName = keyof typeof ROUTES;

export const ROUTE_NAMES = Object.keys(ROUTES) as RouteName[];

/** Opens the page and waits until it, the strip of today and the fonts are there. */
export async function openRoute(page: Page, name: RouteName): Promise<void> {
  const { path, ready } = ROUTES[name];
  await page.goto(path);
  if (name !== "not-found") {
    await expect(page.locator(TODAY)).toBeVisible();
  }
  for (const selector of ready) {
    await expect(page.locator(selector).first()).toBeVisible();
  }
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
}
