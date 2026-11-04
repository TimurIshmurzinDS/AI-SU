import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";
import { canonicalRoute, clearRecent, readRecent, recordRecent } from "./recentHistory";
import "./RecentActivity.css";

const EVENT = "ai-su:recent-navigation";
const keys: Record<string, string> = {
  "/dashboard": "nav.dashboard", "/data-lake": "nav.dataLake", "/map": "nav.map",
  "/agents": "nav.agents", "/reports": "nav.reports", "/analytics": "nav.analytics",
  "/automation": "nav.automation",
  "/about": "nav.about",
};
const COPY = {
  ru: { title: "\u041d\u0435\u0434\u0430\u0432\u043d\u043e \u043e\u0442\u043a\u0440\u044b\u0442\u043e", clear: "\u041e\u0447\u0438\u0441\u0442\u0438\u0442\u044c" },
  kk: { title: "\u0416\u0430\u049b\u044b\u043d\u0434\u0430 \u0430\u0448\u044b\u043b\u0493\u0430\u043d", clear: "\u0422\u0430\u0437\u0430\u043b\u0430\u0443" },
  en: { title: "Recently opened", clear: "Clear history" },
} as const;

export function RecentActivityTracker() {
  const { user } = useAuth();
  const location = useLocation();
  useEffect(() => {
    if (!user) return;
    const route = canonicalRoute(location.pathname, location.search);
    if (!route) return;
    try { recordRecent(window.sessionStorage, user.id, route); window.dispatchEvent(new Event(EVENT)); }
    catch { /* Browser storage may be unavailable. */ }
  }, [user?.id, location.pathname, location.search]);
  return null;
}

export default function RecentActivity() {
  const { user } = useAuth();
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const language = (i18n.resolvedLanguage || i18n.language || "ru").slice(0, 2);
  const copy = COPY[language === "kk" ? "kk" : language === "en" ? "en" : "ru"];
  const [history, setHistory] = useState<{ userId: number; routes: string[] } | null>(null);
  useEffect(() => {
    const sync = () => {
      if (!user) { setHistory(null); return; }
      try { setHistory({ userId: user.id, routes: readRecent(window.sessionStorage, user.id) }); } catch { setHistory({ userId: user.id, routes: [] }); }
    };
    sync(); window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, [user?.id]);
  const current = canonicalRoute(location.pathname, location.search);
  const previous = (history && user && history.userId === user.id ? history.routes : []).filter((route) => route !== current);
  if (!user || previous.length === 0) return null;
  const label = (route: string) => {
    const [path, query] = route.split("?");
    const reportId = query ? new URLSearchParams(query).get("report") : null;
    return `${t(keys[path])}${reportId ? ` #${reportId}` : ""}`;
  };
  const clear = () => {
    try { clearRecent(window.sessionStorage, user.id); } catch { /* Storage is optional. */ }
    setHistory({ userId: user.id, routes: [] });
    window.dispatchEvent(new Event(EVENT));
  };
  return <section className="recent-activity" aria-labelledby="recent-activity-title">
    <div className="recent-activity__heading"><h2 id="recent-activity-title">{copy.title}</h2><button type="button" onClick={clear}>{copy.clear}</button></div>
    <nav aria-label={copy.title}><ul>{previous.map((route) => <li key={route}><Link to={route}>{label(route)}</Link></li>)}</ul></nav>
  </section>;
}
