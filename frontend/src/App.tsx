
import {
  Navigate,
  Route,
  Routes,
} from "react-router-dom";

import AppLayout from "./components/AppLayout";
import HomeRedirect from "./components/HomeRedirect";
import ProtectedRoute from "./components/ProtectedRoute";

import Agents from "./pages/Agents";
import Analytics from "./pages/Analytics";
import Dashboard from "./pages/Dashboard";
import EnergyDataLake from "./pages/EnergyDataLake";
import MapPage from "./pages/Map";
import Login from "./pages/Login";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import Profile from "./pages/Profile";
import Register from "./pages/Register";
import Settings from "./pages/Settings";

import Reports from "./pages/Reports";
import Automation from "./pages/Automation";
export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/login" element={<Login />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/register" element={<Register />} />

      <Route
        element={
          <ProtectedRoute>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/data-lake" element={<EnergyDataLake />} />
        <Route path="/map" element={<MapPage />} />
        <Route path="/agents" element={<Agents />} />
        <Route path="/reports" element={<Reports />} />


        <Route path="/analytics" element={<Analytics />} />

                <Route path="/automation" element={<Automation />} />

        <Route path="/profile" element={<Profile />} />
        <Route path="/settings" element={<Settings />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
