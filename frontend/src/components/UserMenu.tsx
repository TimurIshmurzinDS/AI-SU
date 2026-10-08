
import { ChevronDown, LogOut, Settings, UserRound } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import "./UserMenu.v19.css";

type MenuPosition = { top: number; left: number; width: number };

export default function UserMenu() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<MenuPosition>({ top: 0, left: 0, width: 232 });
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const displayName = user?.full_name?.trim() || user?.email || "User";
  const initials = displayName.split(/\s+/).filter(Boolean).slice(0, 2)
    .map((part) => part[0]?.toUpperCase()).join("") || "U";

  function syncPosition() {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const width = Math.min(232, Math.max(196, window.innerWidth - 24));
    const left = Math.max(12, Math.min(rect.right - width, window.innerWidth - width - 12));
    const below = rect.bottom + 8;
    const top = window.innerHeight - below >= 188 ? below : Math.max(12, rect.top - 196);
    setPosition({ top, left, width });
  }

  useLayoutEffect(() => {
    if (!open) return;
    syncPosition();
    const frame = requestAnimationFrame(syncPosition);
    return () => cancelAnimationFrame(frame);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const reposition = () => syncPosition();
    const outside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) return;
      setOpen(false);
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
      document.removeEventListener("pointerdown", outside, true);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  const go = (path: string) => { setOpen(false); navigate(path); };

  const dropdown = open ? createPortal(
    <div
      ref={menuRef}
      className="v19-user-dropdown"
      role="menu"
      aria-label={t("userMenu.ariaLabel")}
      style={{ top: position.top, left: position.left, width: position.width }}
    >
      <button type="button" className="v19-user-action" role="menuitem" onClick={() => go("/profile")}>
        <span className="v19-user-action-icon"><UserRound size={17} /></span>
        <span className="v19-user-action-text"><strong>{t("userMenu.profile")}</strong><small>{t("userMenu.openAccount")}</small></span>
      </button>
      <button type="button" className="v19-user-action" role="menuitem" onClick={() => go("/settings")}>
        <span className="v19-user-action-icon"><Settings size={17} /></span>
        <span className="v19-user-action-text"><strong>{t("userMenu.settings")}</strong><small>{t("userMenu.themeAndSettings")}</small></span>
      </button>
      <div className="v19-user-divider" />
      <button
        type="button"
        className="v19-user-action v19-user-action-danger"
        role="menuitem"
        onClick={() => { setOpen(false); logout(); navigate("/login", { replace: true }); }}
      >
        <span className="v19-user-action-icon"><LogOut size={17} /></span>
        <span className="v19-user-action-text"><strong>{t("userMenu.signOut")}</strong><small>{t("userMenu.endSession")}</small></span>
      </button>
    </div>,
    document.body,
  ) : null;

  return (
    <>
      <div className="v19-user-menu">
        <button
          ref={triggerRef}
          type="button"
          className="v19-user-trigger"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          <span className="v19-user-avatar">{initials}</span>
          <span className="v19-user-copy"><strong>{displayName}</strong><small>{user?.role || "user"}</small></span>
          <ChevronDown size={15} className={open ? "v19-user-chevron open" : "v19-user-chevron"} />
        </button>
      </div>
      {dropdown}
    </>
  );
}
