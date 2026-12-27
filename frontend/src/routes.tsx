import type { QueryClient } from "@tanstack/react-query";
import { type ComponentType, lazy } from "react";
import { Navigate, Outlet, type RouteObject } from "react-router-dom";

import { LoginPage } from "./auth/LoginPage";
import { RequireAuth } from "./auth/RequireAuth";
import { CardsLayout } from "./components/CardsLayout";
import { MaterialsLayout } from "./components/MaterialsLayout";
import { NotesLayout } from "./components/NotesLayout";
import { ReadingLogLayout } from "./components/ReadingLogLayout";
import { RouteError } from "./components/RouteError";
import { SystemLayout } from "./components/SystemLayout";
import {
  type WarmUp,
  warmCards,
  warmCompleted,
  warmCompletedMaterial,
  warmLoader,
  warmMaterialUpdate,
  warmNote,
  warmNotesSearch,
  warmNoteUpdate,
  warmQueue,
  warmReading,
  warmReadingLogs,
  warmRepeat,
  warmRereading,
} from "./loaders";
import { AchievementAnnouncer } from "./motivation/AchievementAnnouncer";
import { NotFoundPage } from "./pages/NotFoundPage";

// Not `lazy` of a route: the router would keep the old page and its address until the code arrives,
// while a lazy component leaves the wait to the Suspense boundary of the shell.
function lazyPage<Name extends string>(
  load: () => Promise<Record<Name, ComponentType>>,
  name: Name,
) {
  return lazy(async () => {
    const module = await load();
    return { default: module[name] };
  });
}

const AddMaterialPage = lazyPage(
  () => import("./pages/materials/AddMaterialPage"),
  "AddMaterialPage",
);
const CompletedMaterialPage = lazyPage(
  () => import("./pages/materials/CompletedMaterialPage"),
  "CompletedMaterialPage",
);
const ListCompletedMaterialsPage = lazyPage(
  () => import("./pages/materials/ListCompletedMaterialsPage"),
  "ListCompletedMaterialsPage",
);
const ListMaterialsQueuePage = lazyPage(
  () => import("./pages/materials/ListMaterialsQueuePage"),
  "ListMaterialsQueuePage",
);
const ListReadingMaterialsPage = lazyPage(
  () => import("./pages/materials/ListReadingMaterialsPage"),
  "ListReadingMaterialsPage",
);
const ListRepeatMaterialsPage = lazyPage(
  () => import("./pages/materials/ListRepeatMaterialsPage"),
  "ListRepeatMaterialsPage",
);
const ListRereadingMaterialsPage = lazyPage(
  () => import("./pages/materials/ListRereadingMaterialsPage"),
  "ListRereadingMaterialsPage",
);
const UpdateMaterialPage = lazyPage(
  () => import("./pages/materials/UpdateMaterialPage"),
  "UpdateMaterialPage",
);

const SearchNotesPage = lazyPage(() => import("./pages/notes/SearchNotesPage"), "SearchNotesPage");
const AddNotePage = lazyPage(() => import("./pages/notes/AddNotePage"), "AddNotePage");
const GraphPage = lazyPage(() => import("./pages/notes/GraphPage"), "GraphPage");
const NotePage = lazyPage(() => import("./pages/notes/NotePage"), "NotePage");
const UpdateNotePage = lazyPage(() => import("./pages/notes/UpdateNotePage"), "UpdateNotePage");

const ListReadingLogsPage = lazyPage(
  () => import("./pages/reading_log/ListReadingLogsPage"),
  "ListReadingLogsPage",
);
const AddReadingLogPage = lazyPage(
  () => import("./pages/reading_log/AddReadingLogPage"),
  "AddReadingLogPage",
);

const ListCardsPage = lazyPage(() => import("./pages/cards/ListCardsPage"), "ListCardsPage");
const AddCardPage = lazyPage(() => import("./pages/cards/AddCardPage"), "AddCardPage");

const AnalyticsPage = lazyPage(
  () => import("./pages/system/analytics/AnalyticsPage"),
  "AnalyticsPage",
);
const AchievementsPage = lazyPage(
  () => import("./pages/system/AchievementsPage"),
  "AchievementsPage",
);
const SystemBackupPage = lazyPage(
  () => import("./pages/system/SystemBackupPage"),
  "SystemBackupPage",
);
const SystemRestorePage = lazyPage(
  () => import("./pages/system/SystemRestorePage"),
  "SystemRestorePage",
);
const SystemSettingsPage = lazyPage(
  () => import("./pages/system/SystemSettingsPage"),
  "SystemSettingsPage",
);

/** Mounted once for every page behind the login: a change of section keeps what was announced. */
function Announcements() {
  return (
    <>
      <Outlet />
      <AchievementAnnouncer />
    </>
  );
}

/** The routes of the application, with loaders that fill the cache of `queryClient`. */
export function createRoutes(queryClient: QueryClient): RouteObject[] {
  const warmedBy = (warmUp: WarmUp) => ({
    loader: warmLoader(queryClient, warmUp),
    // An open page asks for its next data itself, and only it knows the chosen order and cursor.
    shouldRevalidate: () => false,
  });

  const materials: RouteObject[] = [
    { index: true, element: <Navigate to="reading" replace /> },
    { path: "queue", element: <ListMaterialsQueuePage />, ...warmedBy(warmQueue) },
    { path: "reading", element: <ListReadingMaterialsPage />, ...warmedBy(warmReading) },
    { path: "completed", element: <ListCompletedMaterialsPage />, ...warmedBy(warmCompleted) },
    {
      path: "completed/:materialId",
      element: <CompletedMaterialPage />,
      ...warmedBy(warmCompletedMaterial),
    },
    { path: "repeat", element: <ListRepeatMaterialsPage />, ...warmedBy(warmRepeat) },
    { path: "rereading", element: <ListRereadingMaterialsPage />, ...warmedBy(warmRereading) },
    { path: "add", element: <AddMaterialPage /> },
    { path: "update", element: <UpdateMaterialPage />, ...warmedBy(warmMaterialUpdate) },
  ];
  const notes: RouteObject[] = [
    { index: true, element: <SearchNotesPage />, ...warmedBy(warmNotesSearch) },
    { path: "add", element: <AddNotePage /> },
    { path: "graph", element: <GraphPage /> },
    { path: "note", element: <NotePage />, ...warmedBy(warmNote) },
    { path: ":noteId", element: <NotePage />, ...warmedBy(warmNote) },
    { path: ":noteId/update", element: <UpdateNotePage />, ...warmedBy(warmNoteUpdate) },
  ];
  const readingLogs: RouteObject[] = [
    { index: true, element: <ListReadingLogsPage />, ...warmedBy(warmReadingLogs) },
    { path: "add", element: <AddReadingLogPage /> },
  ];
  const cards: RouteObject[] = [
    { index: true, element: <ListCardsPage />, ...warmedBy(warmCards) },
    { path: "add", element: <AddCardPage /> },
  ];
  const system: RouteObject[] = [
    { index: true, element: <AnalyticsPage /> },
    { path: "achievements", element: <AchievementsPage /> },
    { path: "backup", element: <SystemBackupPage /> },
    { path: "restore", element: <SystemRestorePage /> },
    { path: "settings", element: <SystemSettingsPage /> },
  ];

  return [
    {
      errorElement: <RouteError />,
      // Shown before the first navigation completes, right before the same line of RequireAuth.
      hydrateFallbackElement: <p>Loading…</p>,
      children: [
        { path: "/", element: <Navigate to="/materials" replace /> },
        { path: "/login", element: <LoginPage /> },
        {
          element: <RequireAuth />,
          children: [
            {
              element: <Announcements />,
              children: [
                { path: "/materials", element: <MaterialsLayout />, children: materials },
                { path: "/notes", element: <NotesLayout />, children: notes },
                { path: "/reading_logs", element: <ReadingLogLayout />, children: readingLogs },
                { path: "/cards", element: <CardsLayout />, children: cards },
                { path: "/system", element: <SystemLayout />, children: system },
              ],
            },
          ],
        },
        { path: "*", element: <NotFoundPage /> },
      ],
    },
  ];
}
