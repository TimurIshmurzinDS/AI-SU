import {
  Activity,
  Bot,
  ChartNoAxesCombined,
  Database,
  FileText,
  LayoutDashboard,
  Settings,
  Workflow,
  Zap,
  MapPinned,
} from "lucide-react";

import {
  NavLink,
  Outlet,
} from "react-router-dom";

import {
  useTranslation,
} from "react-i18next";

import ThemeToggle from "./ThemeToggle";
import UserMenu from "./UserMenu";
import LanguageSwitcher from "./LanguageSwitcher";


import HydroBackdrop from "./HydroBackdrop";

import "./AppLayout.v19.css";
export default function AppLayout() {
  const {
    t,
  } = useTranslation();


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
      name: "Карта",
      path: "/map",
      icon: MapPinned,
    },
    {
      name: t("nav.agents"),
      path: "/agents",
      icon: Bot,
    },
    {
      name: t("nav.eOtinish"),
      path: "/e-otinish",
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

      <aside className="sidebar">

        <div className="brand">
          <div className="brand-icon">
            <Zap size={22} />
          </div>

          <div>
            <div className="brand-title">
              AI Energy
            </div>

            <div className="brand-subtitle">
              Kazakhstan
            </div>
          </div>
        </div>


        <div className="sidebar-label">
          {t("nav.platform")}
        </div>


        <nav className="navigation">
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

          <nav className="navigation">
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


          <div className="system-status">

            <div className="status-icon">
              <Activity size={17} />
            </div>

            <div>
              <div
                className="system-status-title"
              >
                {t(
                  "topbar.systemOperational"
                )}
              </div>

              <div
                className="system-status-subtitle"
              >
                {t(
                  "topbar.allServicesAvailable"
                )}
              </div>
            </div>

          </div>

        </div>

      </aside>


      <main className="main">

        <header className="topbar">

          <div className="topbar-product">
            {t("topbar.product")}
          </div>

          <div className="topbar-actions">

            <div className="sync-status">
              <span className="online-dot" />

              {t("topbar.synced")}
            </div>

            <LanguageSwitcher compact />

            <ThemeToggle />

            <UserMenu />

          </div>

        </header>


        <div className="page-content">
          <HydroBackdrop />
<Outlet />
        </div>

      </main>

    </div>
  );
}
