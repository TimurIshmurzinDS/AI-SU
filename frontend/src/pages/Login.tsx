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
  FormEvent,
  useEffect,
  useState,
} from "react";

import {
  Link,
  useNavigate,
} from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import ThemeToggle from "../components/ThemeToggle";

export default function Login() {
  const navigate = useNavigate();

  const {
    login,
    isAuthenticated,
    loading: authLoading,
  } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      navigate("/dashboard", {
        replace: true,
      });
    }
  }, [
    authLoading,
    isAuthenticated,
    navigate,
  ]);

  async function handleSubmit(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (loading) {
      return;
    }

    setError("");

    const normalizedEmail = email.trim();

    if (!normalizedEmail) {
      setError("Введите email.");
      return;
    }

    if (!password) {
      setError("Введите пароль.");
      return;
    }

    setLoading(true);

    try {
      await login(
        normalizedEmail,
        password
      );

      navigate("/dashboard", {
        replace: true,
      });
    } catch (err) {
      if (err instanceof Error) {
        setError(err.message);
      } else {
        setError(
          "Не удалось выполнить вход."
        );
      }
    } finally {
      setLoading(false);
    }
  }

  if (authLoading) {
    return (
      <div className="auth-loading">
        Проверка авторизации...
      </div>
    );
  }

  return (
    <div className="login-page">
      <div className="login-theme-toggle">
        <ThemeToggle />
      </div>

      <section className="login-brand-panel">
        <div className="login-brand-content">
          <div className="login-logo">
            <div className="login-logo-icon">
              <Zap size={25} />
            </div>

            <div>
              <div className="login-logo-title">
                AI Energy KZ
              </div>

              <div className="login-logo-subtitle">
                Intelligent Energy Platform
              </div>
            </div>
          </div>

          <div className="login-hero">
            <div className="page-eyebrow">
              NATIONAL ENERGY INTELLIGENCE
            </div>

            <h1>
              Единая интеллектуальная
              платформа для энергетики
            </h1>

            <p>
              Energy Data Lake, отраслевые
              ИИ-агенты, интеллектуальная
              аналитика и поддержка принятия
              решений в единой цифровой среде.
            </p>
          </div>

          <div className="login-feature-list">
            <div className="login-feature">
              <div className="login-feature-icon">
                <Database size={18} />
              </div>

              <div>
                <strong>
                  Energy Data Lake
                </strong>

                <span>
                  Единое пространство
                  энергетических данных
                </span>
              </div>
            </div>

            <div className="login-feature">
              <div className="login-feature-icon">
                <BrainCircuit size={18} />
              </div>

              <div>
                <strong>
                  AI Agents
                </strong>

                <span>
                  Интеллектуальный анализ,
                  автоматизация и рекомендации
                </span>
              </div>
            </div>

            <div className="login-feature">
              <div className="login-feature-icon">
                <ShieldCheck size={18} />
              </div>

              <div>
                <strong>
                  Human-in-the-Loop
                </strong>

                <span>
                  Решения ИИ проходят
                  экспертную проверку
                </span>
              </div>
            </div>
          </div>
        </div>

        <div className="login-brand-footer">
          AI Energy Center · Kazakhstan
        </div>
      </section>

      <section className="login-form-side">
        <div className="login-form-wrapper">
          <div className="login-form-heading">
            <div className="login-form-icon">
              <LockKeyhole size={21} />
            </div>

            <h2>
              Вход в платформу
            </h2>

            <p>
              Используйте учетную запись
              AI Energy KZ.
            </p>
          </div>

          <form
            className="login-form"
            onSubmit={handleSubmit}
          >
            <label>
              <span>Email</span>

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
                  placeholder="name@organization.kz"
                  disabled={loading}
                />
              </div>
            </label>

            <label>
              <span>Пароль</span>

              <div className="login-input">
                <LockKeyhole size={17} />

                <input
                  type="password"
                  value={password}
                  onChange={(event) =>
                    setPassword(
                      event.target.value
                    )
                  }
                  autoComplete="current-password"
                  placeholder="Введите пароль"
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
                  Запомнить меня
                </span>
              </label>

              <button
                type="button"
                className="login-link"
              >
                Забыли пароль?
              </button>
            </div>

            <button
              type="submit"
              className="login-submit"
              disabled={loading}
            >
              {loading
                ? "Выполняется вход..."
                : "Войти"}

              {!loading && (
                <ArrowRight size={17} />
              )}
            </button>
          </form>

          <div className="register-login-link">
            Нет аккаунта?{" "}

            <Link to="/register">
              Зарегистрироваться
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}