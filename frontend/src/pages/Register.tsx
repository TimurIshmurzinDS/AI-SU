import {
  LockKeyhole,
  Mail,
  UserRound,
  Zap,
} from "lucide-react";

import {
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

import ThemeToggle from "../components/ThemeToggle";
import LanguageSwitcher from "../components/LanguageSwitcher";


const API_URL = (
  (import.meta.env.VITE_API_URL as string | undefined)?.trim()
  || ""
).replace(/\/+$/, "");


export default function Register() {
  const navigate =
    useNavigate();

  const {
    t,
  } = useTranslation();

  const [
    fullName,
    setFullName,
  ] = useState("");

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


  async function handleSubmit(
    event:
      FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    setError("");

    if (
      !email.trim() ||
      !password.trim()
    ) {
      setError(
        t(
          "auth.register.required"
        )
      );

      return;
    }

    setLoading(true);

    try {
      const response =
        await fetch(
          `${API_URL}/api/auth/register`,
          {
            method: "POST",
            credentials: "include",

            headers: {
              "Content-Type":
                "application/json",
            },

            body:
              JSON.stringify({
                email,
                password,
                full_name:
                  fullName.trim() ||
                  null,
              }),
          }
        );

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        const detail = Array.isArray(data?.detail)
          ? data.detail
              .map((item: { msg?: string }) => item?.msg)
              .filter(Boolean)
              .join("; ")
          : typeof data?.detail === "string"
            ? data.detail
            : "";

        throw new Error(detail || t("auth.register.error"));
      }

      navigate("/login");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t(
              "auth.register.error"
            )
      );
    } finally {
      setLoading(false);
    }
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
                AI-Su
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
                "auth.register.eyebrow"
              )}
            </div>

            <h1>
              {t(
                "auth.register.title"
              )}
            </h1>

            <p>
              {t(
                "auth.register.description"
              )}
            </p>

          </div>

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
              <UserRound
                size={21}
              />
            </div>

            <h2>
              {t(
                "auth.register.formTitle"
              )}
            </h2>

            <p>
              {t(
                "auth.register.formDescription"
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
                  "auth.register.fullName"
                )}
              </span>

              <div className="login-input">
                <UserRound
                  size={17}
                />

                <input
                  value={fullName}
                  onChange={(event) =>
                    setFullName(
                      event.target.value
                    )
                  }
                  placeholder={t(
                    "auth.register.fullNamePlaceholder"
                  )}
                />
              </div>
            </label>


            <label>
              <span>
                {t(
                  "auth.register.email"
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
                  placeholder="name@organization.kz"
                />
              </div>
            </label>


            <label>
              <span>
                {t(
                  "auth.register.password"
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
                  placeholder={t(
                    "auth.register.passwordPlaceholder"
                  )}
                />
              </div>
            </label>


            {error && (
              <div className="login-error">
                {error}
              </div>
            )}


            <button
              type="submit"
              className="login-submit"
              disabled={loading}
            >
              {loading
                ? t(
                    "auth.register.submitting"
                  )
                : t(
                    "auth.register.submit"
                  )}
            </button>

          </form>


          <div
            className="register-login-link"
          >
            {t(
              "auth.register.haveAccount"
            )}{" "}

            <Link to="/login">
              {t(
                "auth.register.login"
              )}
            </Link>
          </div>

        </div>

      </section>

    </div>
  );
}
