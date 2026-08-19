import { Navigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";

export default function HomeRedirect() {
  const {
    loading,
    isAuthenticated,
  } = useAuth();

  if (loading) {
    return (
      <div className="auth-loading">
        Загрузка...
      </div>
    );
  }

  return (
    <Navigate
      to={
        isAuthenticated
          ? "/dashboard"
          : "/login"
      }
      replace
    />
  );
}