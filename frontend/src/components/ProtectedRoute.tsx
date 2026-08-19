import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";

interface ProtectedRouteProps {
  children: ReactNode;
}

export default function ProtectedRoute({
  children,
}: ProtectedRouteProps) {
  const authenticated =
    localStorage.getItem("authenticated") === "true";

  if (!authenticated) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
}