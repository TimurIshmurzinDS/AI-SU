import {
  Bell,
  Database,
  LockKeyhole,
  Monitor,
  Palette,
  Settings as SettingsIcon,
} from "lucide-react";

import ThemeToggle from "../components/ThemeToggle";

export default function Settings() {
  return (
    <div>
      <div className="page-heading">
        <div>
          <div className="page-eyebrow">
            PLATFORM
          </div>

          <h1>Settings</h1>

          <p>
            Настройки интерфейса, безопасности,
            уведомлений и интеграций платформы.
          </p>
        </div>
      </div>

      <div className="settings-layout">
        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Palette size={20} />
            </div>

            <div>
              <h2>Appearance</h2>

              <p>
                Настройка внешнего вида платформы.
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>Theme</strong>
              <span>
                Light / Dark interface
              </span>
            </div>

            <ThemeToggle />
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Bell size={20} />
            </div>

            <div>
              <h2>Notifications</h2>

              <p>
                Управление системными уведомлениями.
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>Critical alerts</strong>
              <span>
                Аварийные и предаварийные события
              </span>
            </div>

            <input
              className="settings-checkbox"
              type="checkbox"
              defaultChecked
            />
          </div>

          <div className="settings-row">
            <div>
              <strong>AI agent events</strong>
              <span>
                Завершение анализа и новые рекомендации
              </span>
            </div>

            <input
              className="settings-checkbox"
              type="checkbox"
              defaultChecked
            />
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <LockKeyhole size={20} />
            </div>

            <div>
              <h2>Security</h2>

              <p>
                Настройки безопасности учетной записи.
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>Password</strong>
              <span>
                Изменение пароля пользователя
              </span>
            </div>

            <button className="secondary-button">
              Change password
            </button>
          </div>

          <div className="settings-row">
            <div>
              <strong>Active sessions</strong>
              <span>
                Управление активными сессиями
              </span>
            </div>

            <button className="secondary-button">
              View
            </button>
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Database size={20} />
            </div>

            <div>
              <h2>Integrations</h2>

              <p>
                Внешние платформы и сервисы.
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>E-Otinish</strong>
              <span>
                Government appeals integration
              </span>
            </div>

            <span className="settings-status">
              Not connected
            </span>
          </div>

          <div className="settings-row">
            <div>
              <strong>AI providers</strong>
              <span>
                Anthropic, OpenAI и другие
              </span>
            </div>

            <button className="secondary-button">
              Configure
            </button>
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Monitor size={20} />
            </div>

            <div>
              <h2>Platform</h2>

              <p>
                Системные настройки AI Energy KZ.
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>Language</strong>
              <span>
                Platform interface language
              </span>
            </div>

            <select className="settings-select">
              <option>Русский</option>
              <option>Қазақша</option>
              <option>English</option>
            </select>
          </div>

          <div className="settings-row">
            <div>
              <strong>Environment</strong>
              <span>
                Current application environment
              </span>
            </div>

            <span className="environment-badge">
              DEVELOPMENT
            </span>
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <SettingsIcon size={20} />
            </div>

            <div>
              <h2>Advanced</h2>

              <p>
                Расширенные настройки платформы.
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>Developer tools</strong>
              <span>
                API, logs and debugging
              </span>
            </div>

            <button className="secondary-button">
              Open
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}