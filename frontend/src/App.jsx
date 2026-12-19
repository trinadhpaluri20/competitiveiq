import { Route, Routes } from "react-router-dom";
import { AppShell } from "./components/layout";
import { AdminKeyModal } from "./components/layout/AdminKeyModal";
import { WorkspaceProvider } from "./context/WorkspaceContext";
import {
  AiChatPage,
  AiInsightsPage,
  CompetitorComparisonPage,
  CompetitorDetailPage,
  CompetitorsPage,
  DashboardPage,
  HistoricalTimelinePage,
  IntelligenceFeedPage,
  NotFoundPage,
  ReportsPage,
  SettingsPage,
} from "./pages";

export default function App() {
  return (
    <WorkspaceProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route path="competitors" element={<CompetitorsPage />} />
          <Route path="competitors/:id" element={<CompetitorDetailPage />} />
          <Route path="intelligence" element={<IntelligenceFeedPage />} />
          <Route path="insights" element={<AiInsightsPage />} />
          <Route path="comparison" element={<CompetitorComparisonPage />} />
          <Route path="timeline" element={<HistoricalTimelinePage />} />
          <Route path="chat" element={<AiChatPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
      <AdminKeyModal />
    </WorkspaceProvider>
  );
}
