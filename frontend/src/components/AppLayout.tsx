import { useEffect, useRef, useState } from "react";
import {
  Bot,
  ChartNoAxesCombined,
  Database,
  Droplets,
  FileText,
  Info,
  LayoutDashboard,
  Settings,
  Workflow,
  MapPinned,
} from "lucide-react";

import {
  NavLink,
  Outlet,
} from "react-router-dom";

import {
  useTranslation,
} from "react-i18next";

import { RecentActivityTracker } from "../features/navigation/RecentActivity";
import ThemeToggle from "./ThemeToggle";
import UserMenu from "./UserMenu";
import LanguageSwitcher from "./LanguageSwitcher";



export default function AppLayout() {
  const {
    t,
    i18n,
  } = useTranslation();
  const sidebarRef = useRef<HTMLElement>(null);
  const [hasMoreNavigation, setHasMoreNavigation] = useState(false);
  useEffect(() => {
    const sidebar = sidebarRef.current;
    if (!sidebar) return;
    const update = () => setHasMoreNavigation(sidebar.scrollWidth - sidebar.clientWidth - sidebar.scrollLeft > 2);
    update();
    sidebar.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => { sidebar.removeEventListener("scroll", update); window.removeEventListener("resize", update); };
  }, [i18n.resolvedLanguage]);


  const mainNavigation = [
    {
      name: t("nav.dashboard"),
      path: "/dashboard",
      icon: LayoutDashboard,
    },
    {
      name: t("nav.dataLake"),
      path: "/data-lake",
      icon: Database,
    },
    {
      name: t("nav.map"),
      path: "/map",
      icon: MapPinned,
    },
    {
      name: t("nav.agents"),
      path: "/agents",
      icon: Bot,
    },
    {
      name: t("nav.reports"),
      path: "/reports",
      icon: FileText,
    },
    {
      name: t("nav.analytics"),
      path: "/analytics",
      icon: ChartNoAxesCombined,
    },
  ];


  const automationNavigation = [
    {
      name: t("nav.automation"),
      path: "/automation",
      icon: Workflow,
    },
  ];



  return (
    <div className="app">
      <RecentActivityTracker />

      <aside ref={sidebarRef} className={`sidebar${hasMoreNavigation ? " has-overflow-right" : ""}`}>

        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><Droplets size={21} /></span>
          <div>
            <div className="brand-title">
              AI-SU
            </div>

            <div className="brand-subtitle">
              Kazakhstan
            </div>
          </div>
        </div>


        <div className="sidebar-label">
          {t("nav.platform")}
        </div>


        <nav className="navigation" aria-label={t("nav.platform")}>
          {mainNavigation.map(
            (item) => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  className={({
                    isActive,
                  }) =>
                    `nav-item ${
                      isActive
                        ? "nav-item-active"
                        : ""
                    }`
                  }
                >
                  <Icon size={19} />

                  <span>
                    {item.name}
                  </span>
                </NavLink>
              );
            }
          )}
        </nav>


        <div className="sidebar-section">

          <div className="sidebar-label">
            {t(
              "nav.automationSection"
            )}
          </div>

          <nav className="navigation" aria-label={t("nav.automationSection")}>
            {automationNavigation.map(
              (item) => {
                const Icon =
                  item.icon;

                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    className={({
                      isActive,
                    }) =>
                      `nav-item ${
                        isActive
                          ? "nav-item-active"
                          : ""
                      }`
                    }
                  >
                    <Icon size={19} />

                    <span>
                      {item.name}
                    </span>
                  </NavLink>
                );
              }
            )}
          </nav>

        </div>


        <div className="sidebar-footer">

          <NavLink
            to="/about"
            className={({ isActive }) => `nav-item sidebar-settings ${isActive ? "nav-item-active" : ""}`}
          >
            <Info size={19} />
            <span>{t("nav.about")}</span>
          </NavLink>

          <NavLink
            to="/settings"
            className={({
              isActive,
            }) =>
              `nav-item sidebar-settings ${
                isActive
                  ? "nav-item-active"
                  : ""
              }`
            }
          >
            <Settings size={19} />

            <span>
              {t("nav.settings")}
            </span>
          </NavLink>



        </div>

      </aside>


      <main className="main">

        <header className="topbar">
          <div className="topbar-actions">

            <LanguageSwitcher compact />

            <ThemeToggle />

            <UserMenu />

          </div>

        </header>


        <div className="page-content">
          <Outlet />
        </div>

      </main>

    </div>
  );
}
