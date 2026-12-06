import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { AppLayout } from "./components/AppLayout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuditReportsPage } from "./pages/AuditReportsPage";
import { ConversationDetailPage } from "./pages/ConversationDetailPage";
import { ConversationExplorerPage } from "./pages/ConversationExplorerPage";
import { ExecutiveDashboardPage } from "./pages/ExecutiveDashboardPage";
import { FindingDetailsPage } from "./pages/FindingDetailsPage";
import { FindingExplorerPage } from "./pages/FindingExplorerPage";
import { HumanReviewQueuePage } from "./pages/HumanReviewQueuePage";
import { LoginPage } from "./pages/LoginPage";
import { PerformanceMonitoringPage } from "./pages/PerformanceMonitoringPage";
import { PolicyManagementPage } from "./pages/PolicyManagementPage";

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route element={<AppLayout />}>
              <Route path="/" element={<ExecutiveDashboardPage />} />
              <Route path="/conversations" element={<ConversationExplorerPage />} />
              <Route path="/conversations/:id" element={<ConversationDetailPage />} />
              <Route path="/findings" element={<FindingExplorerPage />} />
              <Route path="/findings/:id" element={<FindingDetailsPage />} />
              <Route path="/policies" element={<PolicyManagementPage />} />
              <Route path="/reviews" element={<HumanReviewQueuePage />} />
              <Route path="/performance" element={<PerformanceMonitoringPage />} />
              <Route path="/reports" element={<AuditReportsPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
