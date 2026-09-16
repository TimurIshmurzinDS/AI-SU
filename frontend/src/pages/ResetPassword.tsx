import { ArrowLeft, ArrowRight, LockKeyhole } from "lucide-react";
import { useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { resetPassword } from "../api/authRecovery";
import AuthRecoveryLayout from "../components/AuthRecoveryLayout";

export default function ResetPassword() {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [complete, setComplete] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    if (token.length < 32) {
      setError(t("auth.recovery.invalidLink"));
      return;
    }
    if (password.length < 12) {
      setError(t("auth.recovery.passwordLength"));
      return;
    }
    if (password !== confirmPassword) {
      setError(t("auth.recovery.passwordMismatch"));
      return;
    }

    setError("");
    setLoading(true);
    try {
      await resetPassword(token, password);
      setComplete(true);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : t("auth.recovery.resetError")
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthRecoveryLayout>
      <div className="login-form-heading">
        <div className="login-form-icon"><LockKeyhole size={21} /></div>
        <h2>{t("auth.recovery.resetTitle")}</h2>
        <p>{t("auth.recovery.resetDescription")}</p>
      </div>

      {complete ? (
        <div className="auth-recovery-result">
          <div className="login-success">{t("auth.recovery.resetSuccess")}</div>
          <Link className="login-submit" to="/login">
            {t("auth.recovery.signIn")}<ArrowRight size={17} />
          </Link>
        </div>
      ) : (
        <form className="login-form" onSubmit={handleSubmit}>
          <label>
            <span>{t("auth.recovery.newPassword")}</span>
            <div className="login-input">
              <LockKeyhole size={17} />
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="new-password"
                placeholder={t("auth.recovery.passwordPlaceholder")}
                disabled={loading}
                autoFocus
              />
            </div>
          </label>
          <label>
            <span>{t("auth.recovery.confirmPassword")}</span>
            <div className="login-input">
              <LockKeyhole size={17} />
              <input
                type="password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                autoComplete="new-password"
                placeholder={t("auth.recovery.confirmPlaceholder")}
                disabled={loading}
              />
            </div>
          </label>
          {error && <div className="login-error">{error}</div>}
          <button type="submit" className="login-submit" disabled={loading}>
            {loading ? t("auth.recovery.saving") : t("auth.recovery.save")}
            {!loading && <ArrowRight size={17} />}
          </button>
        </form>
      )}

      {!complete && (
        <div className="register-login-link auth-recovery-back">
          <Link to="/login"><ArrowLeft size={14} />{t("auth.recovery.backToLogin")}</Link>
        </div>
      )}
    </AuthRecoveryLayout>
  );
}
