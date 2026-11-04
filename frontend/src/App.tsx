
import { lazy, Suspense } from "react";
import {
  Navigate,
  Route,
  Routes,
} from "react-router-dom";

import AppLayout from "./components/AppLayout";
import HomeRedirect from "./components/HomeRedirect";
import ProtectedRoute from "./components/ProtectedRoute";
import { Skeleton } from "./components/ui/Skeleton";
import "./pageFallback.css";
import "./authPages.css";

const About = lazy(() => import("./pages/About"));
const Agents = lazy(() => import("./pages/Agents"));
const Analytics = lazy(() => import("./pages/Analytics"));
const Automation = lazy(() => import("./pages/Automation"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const EnergyDataLake = lazy(() => import("./pages/EnergyDataLake"));
const ForgotPassword = lazy(() => import("./pages/ForgotPassword"));
const Login = lazy(() => import("./pages/Login"));
const MapPage = lazy(() => import("./pages/Map"));
const Profile = lazy(() => import("./pages/Profile"));
const Register = lazy(() => import("./pages/Register"));
const Reports = lazy(() => import("./pages/Reports"));
const ResetPassword = lazy(() => import("./pages/ResetPassword"));
const Settings = lazy(() => import("./pages/Settings"));

function PageFallback() {
  return (
    <div className="hydro-page-fallback" role="status" aria-live="polite" aria-label="Loading page">
      <div className="hydro-page-fallback__frame">
        <Skeleton className="hydro-page-fallback__title" />
        <Skeleton className="hydro-page-fallback__subtitle" />
        <div className="hydro-page-fallback__panel">
          <Skeleton className="hydro-page-fallback__row" />
          <Skeleton className="hydro-page-fallback__row" />
          <Skeleton className="hydro-page-fallback__row" />
        </div>
      </div>
      <span className="hydro-page-fallback__sr">Loading page…</span>
    </div>
  );
}

export default function App() {
  return (
    <Suspense fallback={<PageFallback />}>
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
          <Route path="/about" element={<About />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/data-lake" element={<EnergyDataLake />} />
          <Route path="/map" element={<MapPage />} />
          <Route path="/weather" element={<Navigate to="/map?workspace=forecast" replace />} />
          <Route path="/agents" element={<Agents />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/automation" element={<Automation />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/settings" element={<Settings />} />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
