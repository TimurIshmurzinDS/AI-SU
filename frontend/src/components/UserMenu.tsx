import {
  ChevronDown,
  LogOut,
  Settings,
  UserRound,
} from "lucide-react";

import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";

export default function UserMenu() {
  const navigate = useNavigate();
  const { user, logout } = useAuth();

  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (
        menuRef.current &&
        !menuRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    }

    document.addEventListener("mousedown", handleOutsideClick);

    return () => {
      document.removeEventListener(
        "mousedown",
        handleOutsideClick
      );
    };
  }, []);

  function getInitials() {
    if (user?.full_name) {
      return user.full_name
        .split(" ")
        .filter(Boolean)
        .slice(0, 2)
        .map((part) => part[0])
        .join("")
        .toUpperCase();
    }

    if (user?.email) {
      return user.email.slice(0, 2).toUpperCase();
    }

    return "AI";
  }

  function handleLogout() {
    logout();
    setOpen(false);
    navigate("/login");
  }

  return (
    <div
      className="user-menu-wrapper"
      ref={menuRef}
    >
      <button
        className="user-menu-trigger"
        onClick={() => setOpen((value) => !value)}
      >
        <div className="avatar">
          {getInitials()}
        </div>

        <div className="user-menu-trigger-info">
          <div className="user-name">
            {user?.full_name || "AI Energy User"}
          </div>

          <div className="user-role">
            {user?.role || "user"}
          </div>
        </div>

        <ChevronDown size={15} />
      </button>

      {open && (
        <div className="user-dropdown">
          <div className="user-dropdown-header">
            <div className="user-dropdown-avatar">
              {getInitials()}
            </div>

            <div>
              <strong>
                {user?.full_name || "AI Energy User"}
              </strong>

              <span>
                {user?.email || "No email"}
              </span>
            </div>
          </div>

          <div className="user-dropdown-divider" />

          <button
            onClick={() => {
              navigate("/profile");
              setOpen(false);
            }}
          >
            <UserRound size={16} />
            Profile
          </button>

          <button
            onClick={() => {
              navigate("/settings");
              setOpen(false);
            }}
          >
            <Settings size={16} />
            Settings
          </button>

          <div className="user-dropdown-divider" />

          <button
            className="user-dropdown-logout"
            onClick={handleLogout}
          >
            <LogOut size={16} />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}