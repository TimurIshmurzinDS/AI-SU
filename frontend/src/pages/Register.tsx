import {
  ArrowRight,
  LockKeyhole,
  Mail,
  UserRound,
  Zap,
} from "lucide-react";

import {
  FormEvent,
  useState,
} from "react";

import {
  Link,
  useNavigate,
} from "react-router-dom";

import ThemeToggle from "../components/ThemeToggle";

const API_URL = "http://localhost:8000";

export default function Register() {
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] =
    useState("");

  const [loading, setLoading] =
    useState(false);

  const [error, setError] =
    useState("");

  async function handleSubmit(
    event: FormEvent
  ) {
    event.preventDefault();

    setError("");

    if (
      !email.trim() ||
      !password.trim()
    ) {
      setError(
        "Введите email и пароль."
      );

      return;
    }

    setLoading(true);

    try {
      const response = await fetch(
        `${API_URL}/api/auth/register`,
        {
          method: "POST",

          headers: {
            "Content-Type":
              "application/json",
          },

          body: JSON.stringify({
            email,
            password,
            full_name:
              fullName.trim() || null,
          }),
        }
      );

      if (!response.ok) {
        const data =
          await response.json();

        throw new Error(
          data.detail ||
            "Не удалось зарегистрироваться."
        );
      }

      navigate("/login");
    } catch (err) {
      if (err instanceof Error) {
        setError(err.message);
      } else {
        setError(
          "Ошибка регистрации."
        );
      }
    } finally {
      setLoading(false);
    }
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
              ACCOUNT CREATION
            </div>

            <h1>
              Создание учетной записи
            </h1>

            <p>
              Получите доступ к Energy Data Lake,
              ИИ-агентам, аналитике и будущей
              платформе автоматизации процессов.
            </p>
          </div>
        </div>
      </section>

      <section className="login-form-side">
        <div className="login-form-wrapper">
          <div className="login-form-heading">
            <div className="login-form-icon">
              <UserRound size={21} />
            </div>

            <h2>Регистрация</h2>

            <p>
              Создайте учетную запись
              AI Energy KZ.
            </p>
          </div>

          <form
            className="login-form"
            onSubmit={handleSubmit}
          >
            <label>
              <span>Full name</span>

              <div className="login-input">
                <UserRound size={17} />

                <input
                  value={fullName}
                  onChange={(event) =>
                    setFullName(
                      event.target.value
                    )
                  }
                  placeholder="Имя пользователя"
                />
              </div>
            </label>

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
                  placeholder="name@organization.kz"
                />
              </div>
            </label>

            <label>
              <span>Password</span>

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
                  placeholder="Минимум 8 символов"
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
                ? "Создание..."
                : "Создать аккаунт"}

              {!loading && (
                <ArrowRight size={17} />
              )}
            </button>
          </form>

          <div className="register-login-link">
            Уже есть аккаунт?{" "}

            <Link to="/login">
              Войти
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}