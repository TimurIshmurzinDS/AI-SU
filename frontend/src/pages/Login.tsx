import {
  ArrowRight,
  BrainCircuit,
  Database,
  LockKeyhole,
  Mail,
  ShieldCheck,
  Zap,
} from "lucide-react";

import {
  useEffect,
  useState,
} from "react";

import type {
  FormEvent,
} from "react";

import {
  Link,
  useNavigate,
} from "react-router-dom";

import {
  useTranslation,
} from "react-i18next";

import {
  useAuth,
} from "../auth/AuthContext";

import ThemeToggle from "../components/ThemeToggle";
import LanguageSwitcher from "../components/LanguageSwitcher";


export default function Login() {
  const navigate =
    useNavigate();

  const {
    t,
  } = useTranslation();

  const {
    login,
    isAuthenticated,
    loading: authLoading,
  } = useAuth();

  const [
    email,
    setEmail,
  ] = useState("");

  const [
    password,
    setPassword,
  ] = useState("");

  const [
    loading,
    setLoading,
  ] = useState(false);

  const [
    error,
    setError,
  ] = useState("");


  useEffect(() => {
    if (
      !authLoading &&
      isAuthenticated
    ) {
      navigate(
        "/dashboard",
        {
          replace: true,
        }
      );
    }
  }, [
    authLoading,
    isAuthenticated,
    navigate,
  ]);


  async function handleSubmit(
    event:
      FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (loading) {
      return;
    }

    setError("");

    const normalizedEmail =
      email.trim();

    if (!normalizedEmail) {
      setError(
        t(
          "auth.login.emailRequired"
        )
      );

      return;
    }

    if (!password) {
      setError(
        t(
          "auth.login.passwordRequired"
        )
      );

      return;
    }

    setLoading(true);

    try {
      await login(
        normalizedEmail,
        password
      );

      navigate(
        "/dashboard",
        {
          replace: true,
        }
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t(
              "auth.login.loginError"
            )
      );
    } finally {
      setLoading(false);
    }
  }


  if (authLoading) {
    return (
      <div className="auth-loading">
        {t(
          "auth.login.checking"
        )}
      </div>
    );
  }


  return (
    <div className="login-page">

      <div
        className="login-theme-toggle"
        style={{
          display: "flex",
          gap: 8,
          alignItems: "center",
        }}
      >
        <LanguageSwitcher compact />
        <ThemeToggle />
      </div>


      <section
        className="login-brand-panel"
      >
        <div
          className="login-brand-content"
        >

          <div className="login-logo">
            <div
              className="login-logo-icon"
            >
              <Zap size={25} />
            </div>

            <div>
              <div
                className="login-logo-title"
              >
                AI Energy KZ
              </div>

              <div
                className="login-logo-subtitle"
              >
                Intelligent Energy Platform
              </div>
            </div>
          </div>


          <div className="login-hero">

            <div className="page-eyebrow">
              {t(
                "auth.login.eyebrow"
              )}
            </div>

            <h1>
              {t(
                "auth.login.title"
              )}
            </h1>

            <p>
              {t(
                "auth.login.description"
              )}
            </p>

          </div>


          <div
            className="login-feature-list"
          >

            <div className="login-feature">
              <div
                className="login-feature-icon"
              >
                <Database size={18} />
              </div>

              <div>
                <strong>
                  {t(
                    "auth.login.dataLakeTitle"
                  )}
                </strong>

                <span>
                  {t(
                    "auth.login.dataLakeDescription"
                  )}
                </span>
              </div>
            </div>


            <div className="login-feature">
              <div
                className="login-feature-icon"
              >
                <BrainCircuit
                  size={18}
                />
              </div>

              <div>
                <strong>
                  {t(
                    "auth.login.agentsTitle"
                  )}
                </strong>

                <span>
                  {t(
                    "auth.login.agentsDescription"
                  )}
                </span>
              </div>
            </div>


            <div className="login-feature">
              <div
                className="login-feature-icon"
              >
                <ShieldCheck
                  size={18}
                />
              </div>

              <div>
                <strong>
                  {t(
                    "auth.login.hitlTitle"
                  )}
                </strong>

                <span>
                  {t(
                    "auth.login.hitlDescription"
                  )}
                </span>
              </div>
            </div>

          </div>

        </div>


        <div
          className="login-brand-footer"
        >
          AI Energy Center · Kazakhstan
        </div>
      </section>


      <section
        className="login-form-side"
      >

        <div
          className="login-form-wrapper"
        >

          <div
            className="login-form-heading"
          >
            <div
              className="login-form-icon"
            >
              <LockKeyhole
                size={21}
              />
            </div>

            <h2>
              {t(
                "auth.login.formTitle"
              )}
            </h2>

            <p>
              {t(
                "auth.login.formDescription"
              )}
            </p>
          </div>


          <form
            className="login-form"
            onSubmit={handleSubmit}
          >

            <label>
              <span>
                {t(
                  "auth.login.email"
                )}
              </span>

              <div className="login-input">
                <Mail size={17} />

                <input
                  type="email"
                  value={email}
                  onChange={(event) =>
                    setEmail(
                      event.target.value
                    )
                  }
                  autoComplete="email"
                  placeholder={t(
                    "auth.login.emailPlaceholder"
                  )}
                  disabled={loading}
                />
              </div>
            </label>


            <label>
              <span>
                {t(
                  "auth.login.password"
                )}
              </span>

              <div className="login-input">
                <LockKeyhole
                  size={17}
                />

                <input
                  type="password"
                  value={password}
                  onChange={(event) =>
                    setPassword(
                      event.target.value
                    )
                  }
                  autoComplete="current-password"
                  placeholder={t(
                    "auth.login.passwordPlaceholder"
                  )}
                  disabled={loading}
                />
              </div>
            </label>


            {error && (
              <div className="login-error">
                {error}
              </div>
            )}


            <div className="login-options">

              <label className="remember-me">
                <input
                  type="checkbox"
                  defaultChecked
                />

                <span>
                  {t(
                    "auth.login.remember"
                  )}
                </span>
              </label>


              <Link
                to="/forgot-password"
                className="login-link"
              >
                {t(
                  "auth.login.forgot"
                )}
              </Link>

            </div>


            <button
              type="submit"
              className="login-submit"
              disabled={loading}
            >
              {loading
                ? t(
                    "auth.login.submitting"
                  )
                : t(
                    "auth.login.submit"
                  )}

              {!loading && (
                <ArrowRight
                  size={17}
                />
              )}
            </button>

          </form>


          <div
            className="register-login-link"
          >
            {t(
              "auth.login.noAccount"
            )}{" "}

            <Link to="/register">
              {t(
                "auth.login.register"
              )}
            </Link>
          </div>

        </div>

      </section>

    </div>
  );
}
