import {
  Navigate,
  Route,
  Routes,
} from "react-router-dom";

import AppLayout from "./components/AppLayout";
import HomeRedirect from "./components/HomeRedirect";
import ProtectedRoute from "./components/ProtectedRoute";

import Agents from "./pages/Agents";
import Dashboard from "./pages/Dashboard";
import Login from "./pages/Login";
import Profile from "./pages/Profile";
import Register from "./pages/Register";
import Settings from "./pages/Settings";

import PlaceholderPage from "./pages/PlaceholderPage";

export default function App() {
  return (
    <Routes>
      <Route
        path="/"
        element={<HomeRedirect />}
      />

      <Route
        path="/login"
        element={<Login />}
      />

      <Route
        path="/register"
        element={<Register />}
      />

      <Route
        element={
          <ProtectedRoute>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route
          path="/dashboard"
          element={<Dashboard />}
        />

        <Route
          path="/data-lake"
          element={
            <PlaceholderPage
              title="Energy Data Lake"
              description="Источники данных, наборы данных, документы и Knowledge Graph."
            />
          }
        />

        <Route
          path="/agents"
          element={<Agents />}
        />

        <Route
          path="/e-otinish"
          element={
            <PlaceholderPage
              title="E-Otinish"
              description="ИИ-агент для обработки и анализа обращений."
            />
          }
        />

        <Route
          path="/analytics"
          element={
            <PlaceholderPage
              title="Energy Analytics"
              description="Прогнозирование, анализ и обнаружение аномалий."
            />
          }
        />

        <Route
          path="/automation"
          element={
            <PlaceholderPage
              title="Automation"
              description="Конструктор AI workflows и автоматизаций."
            />
          }
        />

        <Route
          path="/profile"
          element={<Profile />}
        />

        <Route
          path="/settings"
          element={<Settings />}
        />
      </Route>

      <Route
        path="*"
        element={<Navigate to="/" replace />}
      />
    </Routes>
  );
}