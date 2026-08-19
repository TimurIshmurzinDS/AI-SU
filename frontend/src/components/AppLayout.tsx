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
} from "lucide-react";

import {
  NavLink,
  Outlet,
} from "react-router-dom";

import ThemeToggle from "./ThemeToggle";
import UserMenu from "./UserMenu";

const mainNavigation = [
  {
    name: "Dashboard",
    path: "/dashboard",
    icon: LayoutDashboard,
  },
  {
    name: "Energy Data Lake",
    path: "/data-lake",
    icon: Database,
  },
  {
    name: "AI Agents",
    path: "/agents",
    icon: Bot,
  },
  {
    name: "E-Otinish",
    path: "/e-otinish",
    icon: FileText,
  },
  {
    name: "Analytics",
    path: "/analytics",
    icon: ChartNoAxesCombined,
  },
];

const automationNavigation = [
  {
    name: "Automation",
    path: "/automation",
    icon: Workflow,
  },
];

export default function AppLayout() {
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
          PLATFORM
        </div>

        <nav className="navigation">
          {mainNavigation.map((item) => {
            const Icon = item.icon;

            return (
              <NavLink
                key={item.path}
                to={item.path}
                className={({ isActive }) =>
                  `nav-item ${
                    isActive
                      ? "nav-item-active"
                      : ""
                  }`
                }
              >
                <Icon size={19} />

                <span>{item.name}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-section">
          <div className="sidebar-label">
            AUTOMATION
          </div>

          <nav className="navigation">
            {automationNavigation.map((item) => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  className={({ isActive }) =>
                    `nav-item ${
                      isActive
                        ? "nav-item-active"
                        : ""
                    }`
                  }
                >
                  <Icon size={19} />
                  <span>{item.name}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        <div className="sidebar-footer">
          <NavLink
            to="/settings"
            className={({ isActive }) =>
              `nav-item sidebar-settings ${
                isActive
                  ? "nav-item-active"
                  : ""
              }`
            }
          >
            <Settings size={19} />
            <span>Settings</span>
          </NavLink>

          <div className="system-status">
            <div className="status-icon">
              <Activity size={17} />
            </div>

            <div>
              <div className="system-status-title">
                System operational
              </div>

              <div className="system-status-subtitle">
                All services available
              </div>
            </div>
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div className="topbar-product">
            AI ENERGY KZ
          </div>

          <div className="topbar-actions">
            <div className="sync-status">
              <span className="online-dot" />
              Data synced
            </div>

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