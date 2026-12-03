import { Navigate, Outlet, useLocation } from "react-router";
import { FullPageSpinner } from "../components/ui";
import { useAuth } from "./AuthContext";

/** Renders child routes only for signed-in users; others go to /login and come back after. */
export function ProtectedRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <FullPageSpinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}
