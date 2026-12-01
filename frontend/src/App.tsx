import { BrowserRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "./auth/AuthContext";
import RequireAuth from "./auth/RequireAuth";
import Layout from "./components/Layout";
import LoginPage from "./pages/LoginPage";
import ArchivePage from "./pages/ArchivePage";
import BackupPage from "./pages/BackupPage";
import CustomersPage from "./pages/CustomersPage";
import EventsPage from "./pages/EventsPage";
import ProductsPage from "./pages/ProductsPage";
import QuotationsPage from "./pages/QuotationsPage";
import ProjectsPage from "./pages/ProjectsPage";
import ProjectDetailPage from "./pages/ProjectDetailPage";
import QuotationEditorPage from "./pages/QuotationEditorPage";
import SchedulePage from "./pages/SchedulePage";
import TermsPage from "./pages/TermsPage";
import NotIncludedItemsPage from "./pages/NotIncludedItemsPage";
import "./app.css";

const queryClient = new QueryClient();

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              element={
                <RequireAuth>
                  <Layout />
                </RequireAuth>
              }
            >
              <Route path="/" element={<QuotationsPage />} />
              <Route path="/quotations/new" element={<QuotationEditorPage />} />
              <Route path="/quotations/:id" element={<QuotationEditorPage />} />
              <Route path="/projects" element={<ProjectsPage />} />
              <Route path="/projects/:id" element={<ProjectDetailPage />} />
              <Route path="/schedule" element={<SchedulePage />} />
              <Route path="/events" element={<EventsPage />} />
              <Route path="/archive" element={<ArchivePage />} />
              <Route path="/backup" element={<BackupPage />} />
              <Route path="/customers" element={<CustomersPage />} />
              <Route path="/products" element={<ProductsPage />} />
              <Route path="/terms" element={<TermsPage />} />
              <Route path="/not-included" element={<NotIncludedItemsPage />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
