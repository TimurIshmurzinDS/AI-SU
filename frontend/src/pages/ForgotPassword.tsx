import { ArrowLeft, ArrowRight, KeyRound, Mail } from "lucide-react";
import { useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { forgotPassword } from "../api/authRecovery";
import AuthRecoveryLayout from "../components/AuthRecoveryLayout";

export default function ForgotPassword() {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  const [developmentUrl, setDevelopmentUrl] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    const normalizedEmail = email.trim();
    if (!normalizedEmail) {
      setError(t("auth.recovery.emailRequired"));
      return;
    }

    setError("");
    setLoading(true);
    try {
      const response = await forgotPassword(normalizedEmail);
      setDevelopmentUrl(response.development_reset_url);
      setSent(true);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : t("auth.recovery.requestError")
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthRecoveryLayout>
      <div className="login-form-heading">
        <div className="login-form-icon"><KeyRound size={21} /></div>
        <h2>{t("auth.recovery.forgotTitle")}</h2>
        <p>{t("auth.recovery.forgotDescription")}</p>
      </div>

      {sent ? (
        <div className="auth-recovery-result">
          <div className="login-success">{t("auth.recovery.sent")}</div>
          {developmentUrl && (
            <a className="login-submit" href={developmentUrl}>
              {t("auth.recovery.openDevelopmentLink")}
              <ArrowRight size={17} />
            </a>
          )}
          {developmentUrl && (
            <p className="auth-recovery-note">
              {t("auth.recovery.developmentNote")}
            </p>
          )}
        </div>
      ) : (
        <form className="login-form" onSubmit={handleSubmit}>
          <label>
            <span>{t("auth.login.email")}</span>
            <div className="login-input">
              <Mail size={17} />
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                placeholder={t("auth.login.emailPlaceholder")}
                disabled={loading}
                autoFocus
              />
            </div>
          </label>
          {error && <div className="login-error">{error}</div>}
          <button type="submit" className="login-submit" disabled={loading}>
            {loading ? t("auth.recovery.sending") : t("auth.recovery.send")}
            {!loading && <ArrowRight size={17} />}
          </button>
        </form>
      )}

      <div className="register-login-link auth-recovery-back">
        <Link to="/login"><ArrowLeft size={14} />{t("auth.recovery.backToLogin")}</Link>
      </div>
    </AuthRecoveryLayout>
  );
}
