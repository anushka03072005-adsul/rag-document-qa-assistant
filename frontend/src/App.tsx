import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { AppLayout } from "./components/AppLayout";
import { ChatPage } from "./pages/ChatPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EvalPage } from "./pages/EvalPage";
import { LoginPage } from "./pages/LoginPage";
import { WorkspaceLayout } from "./pages/WorkspaceLayout";
import { WorkspacesPage } from "./pages/WorkspacesPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route index element={<WorkspacesPage />} />
            <Route path="eval" element={<EvalPage />} />
            <Route path="w/:workspaceId" element={<WorkspaceLayout />}>
              <Route index element={<Navigate to="chat" replace />} />
              <Route path="chat/:conversationId?" element={<ChatPage />} />
              <Route path="documents" element={<DocumentsPage />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
