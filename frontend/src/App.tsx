import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";

import { LoginPage } from "./auth/LoginPage";
import { createQueryClient } from "./auth/queryClient";
import { RequireAuth } from "./auth/RequireAuth";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ContextMenuProvider } from "./contexts/ContextMenuContext";
import { MaterialsLayout } from "./components/MaterialsLayout";
import { NotesLayout } from "./components/NotesLayout";
import { ReadingLogLayout } from "./components/ReadingLogLayout";
import { CardsLayout } from "./components/CardsLayout";
import { SystemLayout } from "./components/SystemLayout";
import { MotionSync } from "./motion/MotionSync";
import { Toaster, ToasterProvider } from "./motion/Toaster";
import { AchievementAnnouncer } from "./motivation/AchievementAnnouncer";
import { ThemeSync } from "./theme/ThemeSync";

const AddMaterialPage = lazy(() =>
  import("./pages/materials/AddMaterialPage").then((m) => ({ default: m.AddMaterialPage })),
);
const CompletedMaterialPage = lazy(() =>
  import("./pages/materials/CompletedMaterialPage").then((m) => ({
    default: m.CompletedMaterialPage,
  })),
);
const ListCompletedMaterialsPage = lazy(() =>
  import("./pages/materials/ListCompletedMaterialsPage").then((m) => ({
    default: m.ListCompletedMaterialsPage,
  })),
);
const ListMaterialsQueuePage = lazy(() =>
  import("./pages/materials/ListMaterialsQueuePage").then((m) => ({
    default: m.ListMaterialsQueuePage,
  })),
);
const ListReadingMaterialsPage = lazy(() =>
  import("./pages/materials/ListReadingMaterialsPage").then((m) => ({
    default: m.ListReadingMaterialsPage,
  })),
);
const ListRepeatMaterialsPage = lazy(() =>
  import("./pages/materials/ListRepeatMaterialsPage").then((m) => ({
    default: m.ListRepeatMaterialsPage,
  })),
);
const ListRereadingMaterialsPage = lazy(() =>
  import("./pages/materials/ListRereadingMaterialsPage").then((m) => ({
    default: m.ListRereadingMaterialsPage,
  })),
);
const UpdateMaterialPage = lazy(() =>
  import("./pages/materials/UpdateMaterialPage").then((m) => ({ default: m.UpdateMaterialPage })),
);
const AddNotePage = lazy(() =>
  import("./pages/notes/AddNotePage").then((m) => ({ default: m.AddNotePage })),
);
const GraphPage = lazy(() =>
  import("./pages/notes/GraphPage").then((m) => ({ default: m.GraphPage })),
);
const UpdateNotePage = lazy(() =>
  import("./pages/notes/UpdateNotePage").then((m) => ({ default: m.UpdateNotePage })),
);
const NotePage = lazy(() =>
  import("./pages/notes/NotePage").then((m) => ({ default: m.NotePage })),
);
const SearchNotesPage = lazy(() =>
  import("./pages/notes/SearchNotesPage").then((m) => ({ default: m.SearchNotesPage })),
);
const ListReadingLogsPage = lazy(() =>
  import("./pages/reading_log/ListReadingLogsPage").then((m) => ({
    default: m.ListReadingLogsPage,
  })),
);
const AddReadingLogPage = lazy(() =>
  import("./pages/reading_log/AddReadingLogPage").then((m) => ({ default: m.AddReadingLogPage })),
);
const ListCardsPage = lazy(() =>
  import("./pages/cards/ListCardsPage").then((m) => ({ default: m.ListCardsPage })),
);
const AddCardPage = lazy(() =>
  import("./pages/cards/AddCardPage").then((m) => ({ default: m.AddCardPage })),
);
const AnalyticsPage = lazy(() =>
  import("./pages/system/analytics/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage })),
);
const AchievementsPage = lazy(() =>
  import("./pages/system/AchievementsPage").then((m) => ({ default: m.AchievementsPage })),
);
const SystemBackupPage = lazy(() =>
  import("./pages/system/SystemBackupPage").then((m) => ({ default: m.SystemBackupPage })),
);
const SystemRestorePage = lazy(() =>
  import("./pages/system/SystemRestorePage").then((m) => ({ default: m.SystemRestorePage })),
);
const SystemSettingsPage = lazy(() =>
  import("./pages/system/SystemSettingsPage").then((m) => ({ default: m.SystemSettingsPage })),
);

const defaultQueryClient = createQueryClient();

/** Mounted once for every page behind the login: a change of section keeps what was announced. */
function Announcements() {
  return (
    <>
      <Outlet />
      <AchievementAnnouncer />
    </>
  );
}

type AppProps = {
  queryClient?: QueryClient;
};

export function App({ queryClient = defaultQueryClient }: AppProps) {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeSync />
      <MotionSync />
      <ToasterProvider>
        <ContextMenuProvider>
          <Routes>
            <Route path="/" element={<Navigate to="/materials" replace />} />
            <Route path="/login" element={<LoginPage />} />
            <Route element={<RequireAuth />}>
              <Route element={<Announcements />}>
                <Route path="/materials" element={<MaterialsLayout />}>
                  <Route index element={<Navigate to="reading" replace />} />
                  <Route path="queue" element={<ListMaterialsQueuePage />} />
                  <Route path="reading" element={<ListReadingMaterialsPage />} />
                  <Route path="completed" element={<ListCompletedMaterialsPage />} />
                  <Route path="completed/:materialId" element={<CompletedMaterialPage />} />
                  <Route path="repeat" element={<ListRepeatMaterialsPage />} />
                  <Route path="rereading" element={<ListRereadingMaterialsPage />} />
                  <Route path="add" element={<AddMaterialPage />} />
                  <Route path="update" element={<UpdateMaterialPage />} />
                </Route>
                <Route path="/notes" element={<NotesLayout />}>
                  <Route index element={<SearchNotesPage />} />
                  <Route path="add" element={<AddNotePage />} />
                  <Route path="graph" element={<GraphPage />} />
                  <Route path="note" element={<NotePage />} />
                  <Route path=":noteId" element={<NotePage />} />
                  <Route path=":noteId/update" element={<UpdateNotePage />} />
                </Route>
                <Route path="/reading_logs" element={<ReadingLogLayout />}>
                  <Route index element={<ListReadingLogsPage />} />
                  <Route path="add" element={<AddReadingLogPage />} />
                </Route>
                <Route path="/cards" element={<CardsLayout />}>
                  <Route index element={<ListCardsPage />} />
                  <Route path="add" element={<AddCardPage />} />
                </Route>
                <Route path="/system" element={<SystemLayout />}>
                  <Route index element={<AnalyticsPage />} />
                  <Route path="achievements" element={<AchievementsPage />} />
                  <Route path="backup" element={<SystemBackupPage />} />
                  <Route path="restore" element={<SystemRestorePage />} />
                  <Route path="settings" element={<SystemSettingsPage />} />
                </Route>
              </Route>
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
          <Toaster />
        </ContextMenuProvider>
      </ToasterProvider>
    </QueryClientProvider>
  );
}
