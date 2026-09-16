import type { ReactNode } from "react";
import { Zap } from "lucide-react";
import { useTranslation } from "react-i18next";

import LanguageSwitcher from "./LanguageSwitcher";
import ThemeToggle from "./ThemeToggle";

export default function AuthRecoveryLayout({ children }: { children: ReactNode }) {
  const { t } = useTranslation();

  return (
    <div className="login-page">
      <div className="login-theme-toggle auth-recovery-controls">
        <LanguageSwitcher compact />
        <ThemeToggle />
      </div>

      <section className="login-brand-panel">
        <div className="login-brand-content">
          <div className="login-logo">
            <div className="login-logo-icon"><Zap size={25} /></div>
            <div>
              <div className="login-logo-title">AI Energy KZ</div>
              <div className="login-logo-subtitle">Intelligent Energy Platform</div>
            </div>
          </div>
          <div className="login-hero auth-recovery-hero">
            <div className="page-eyebrow">{t("auth.login.eyebrow")}</div>
            <h1>{t("auth.recovery.brandTitle")}</h1>
            <p>{t("auth.recovery.brandDescription")}</p>
          </div>
        </div>
        <div className="login-brand-footer">AI Energy Center · Kazakhstan</div>
      </section>

      <section className="login-form-side">
        <div className="login-form-wrapper">{children}</div>
      </section>
    </div>
  );
}
