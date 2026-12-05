import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Navigate, Route, Routes } from "react-router-dom";

import { LoginPage } from "./auth/LoginPage";
import { createQueryClient } from "./auth/queryClient";
import { RequireAuth } from "./auth/RequireAuth";
import { ContextMenuProvider } from "./contexts/ContextMenuContext";
import { MaterialsLayout } from "./components/MaterialsLayout";
import { NotesLayout } from "./components/NotesLayout";
import { AddMaterialPage } from "./pages/materials/AddMaterialPage";
import { CompletedMaterialPage } from "./pages/materials/CompletedMaterialPage";
import { ListCompletedMaterialsPage } from "./pages/materials/ListCompletedMaterialsPage";
import { ListMaterialsQueuePage } from "./pages/materials/ListMaterialsQueuePage";
import { ListReadingMaterialsPage } from "./pages/materials/ListReadingMaterialsPage";
import { ListRepeatMaterialsPage } from "./pages/materials/ListRepeatMaterialsPage";
import { UpdateMaterialPage } from "./pages/materials/UpdateMaterialPage";
import { AddNotePage } from "./pages/notes/AddNotePage";
import { GraphPage } from "./pages/notes/GraphPage";
import { UpdateNotePage } from "./pages/notes/UpdateNotePage";
import { NotePage } from "./pages/notes/NotePage";
import { SearchNotesPage } from "./pages/notes/SearchNotesPage";
import { ReadingLogLayout } from "./components/ReadingLogLayout.tsx";
import { ListReadingLogsPage } from "./pages/reading_log/ListReadingLogsPage.tsx";
import { AddReadingLogPage } from "./pages/reading_log/AddReadingLogPage.tsx";
import { CardsLayout } from "./components/CardsLayout.tsx";
import { ListCardsPage } from "./pages/cards/ListCardsPage.tsx";
import { AddCardPage } from "./pages/cards/AddCardPage.tsx";
import { SystemLayout } from "./components/SystemLayout.tsx";
import { SystemGraphicsPage } from "./pages/system/SystemGraphicsPage.tsx";
import { SystemBackupPage } from "./pages/system/SystemBackupPage.tsx";
import { SystemRestorePage } from "./pages/system/SystemRestorePage.tsx";
import { NotFoundPage } from "./pages/NotFoundPage.tsx";

const defaultQueryClient = createQueryClient();

type AppProps = {
  queryClient?: QueryClient;
};

export function App({ queryClient = defaultQueryClient }: AppProps) {
  return (
    <QueryClientProvider client={queryClient}>
      <ContextMenuProvider>
        <Routes>
          <Route path="/" element={<Navigate to="/materials" replace />} />
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireAuth />}>
            <Route path="/materials" element={<MaterialsLayout />}>
              <Route index element={<Navigate to="reading" replace />} />
              <Route path="queue" element={<ListMaterialsQueuePage />} />
              <Route path="reading" element={<ListReadingMaterialsPage />} />
              <Route path="completed" element={<ListCompletedMaterialsPage />} />
              <Route path="completed/:materialId" element={<CompletedMaterialPage />} />
              <Route path="repeat" element={<ListRepeatMaterialsPage />} />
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
              <Route index element={<SystemGraphicsPage />} />
              <Route path="backup" element={<SystemBackupPage />} />
              <Route path="restore" element={<SystemRestorePage />} />
            </Route>
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </ContextMenuProvider>
    </QueryClientProvider>
  );
}
