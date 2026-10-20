import {
  Bell,
  Database,
  Bot,
  LoaderCircle,
  LockKeyhole,
  Monitor,
  Palette,
  Save,
  Settings as SettingsIcon,
} from "lucide-react";

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import "./Settings.css";
import {
  getSettings,
  getCredentials,
  getLlmCatalog,
  getLlmPreference,
  getLlmHealth,
  updateLlmPreference,
  changePassword,
  updateSettings,
} from "../api/account";

import type {
  UserSettings,
  Credential,
} from "../api/account";

import type {
  AppLanguage,
} from "../i18n";
import { SatelliteProviderStatus } from "../components/settings/SatelliteProviderStatus";

export default function Settings() {
  const { t, i18n } = useTranslation();

  const [settings, setSettings] =
    useState<UserSettings | null>(null);

  const [loading, setLoading] =
    useState(true);

  const [saving, setSaving] =
    useState(false);

  const [error, setError] =
    useState("");

  const [success, setSuccess] =
    useState("");

  const [passwords, setPasswords] = useState({ current: "", next: "" });
  const [showPasswordForm, setShowPasswordForm] = useState(false);
  const [credentials, setCredentials] = useState<Credential[]>([]);
  const [llm, setLlm] = useState<{
    provider: "anthropic";
    credential_id: number | null;
    model: string;
  }>({ provider: "anthropic", credential_id: null, model: "" });
  const [models, setModels] = useState<string[]>([]);
  const [loadingModels, setLoadingModels] = useState(false);
  const [llmHealth, setLlmHealth] = useState<Awaited<ReturnType<typeof getLlmHealth>> | null>(null);

  const applyTheme = useCallback(
    (theme: "light" | "dark") => {
      document.documentElement.setAttribute(
        "data-theme",
        theme
      );

      localStorage.setItem(
        "theme",
        theme
      );
    },
    []
  );

  const loadSettings = useCallback(
    async () => {
      setLoading(true);
      setError("");

      try {
        const [data, credentialItems, preference] = await Promise.all([
          getSettings(), getCredentials(), getLlmPreference(),
        ]);
        setCredentials(credentialItems);
        void getLlmHealth().then(setLlmHealth).catch(() => setLlmHealth(null));
        if (preference) {
          setLlm({
            provider: preference.provider,
            credential_id: preference.credential_id,
            model: preference.model,
          });
        }

        const domThemeV23 =
          document.documentElement
            .getAttribute("data-theme");

        const storedThemeV23 =
          localStorage.getItem("theme");

        const uiThemeV23: "light" | "dark" =
          domThemeV23 === "light" || domThemeV23 === "dark"
            ? domThemeV23
            : storedThemeV23 === "light" || storedThemeV23 === "dark"
              ? storedThemeV23
              : data.theme;

        setSettings({
          ...data,
          theme: uiThemeV23,
        });

        if (
          domThemeV23 !== "light"
          && domThemeV23 !== "dark"
        ) {
          applyTheme(uiThemeV23);
        }

        if (i18n.language !== data.language) {
          await i18n.changeLanguage(data.language);
        }
      } catch {
        setError(t("settings.loadError"));
      } finally {
        setLoading(false);
      }
    },
    [
      applyTheme,
      i18n,
    ]
  );

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  async function saveChanges() {
    if (!settings) {
      return;
    }

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const updated =
        await updateSettings(settings);

      if (llm.model) {
        await updateLlmPreference(llm);
      }

      setSettings(updated);

      applyTheme(updated.theme);

      await i18n.changeLanguage(
        updated.language
      );

      localStorage.setItem(
        "language",
        updated.language
      );

      setSuccess(
        t("settings.saved")
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("settings.saveError"));
    } finally {
      setSaving(false);
    }
  }

  async function loadModels() {
    setLoadingModels(true);
    setError("");
    try {
      const catalog = await getLlmCatalog(llm.provider, llm.credential_id);
      setModels(catalog.models.map((item) => item.id));
      if (catalog.error) setError(catalog.error === "LLM_AUTHENTICATION_FAILED"
        ? t("settings.integrations.llmAuthError")
        : catalog.error);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("settings.integrations.modelsError"));
    } finally {
      setLoadingModels(false);
    }
  }

  async function submitPasswordChange() {
    setError("");
    setSuccess("");
    try {
      await changePassword(passwords.current, passwords.next);
      setPasswords({ current: "", next: "" });
      setShowPasswordForm(false);
      setSuccess(t("settings.security.changed"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("settings.security.changeError"));
    }
  }

  function updateLocalSetting<
    K extends keyof UserSettings
  >(
    key: K,
    value: UserSettings[K]
  ) {
    setSettings((current) => {
      if (!current) {
        return current;
      }

      return {
        ...current,
        [key]: value,
      };
    });
  }


  async function changeThemeV23(
    theme: "light" | "dark"
  ) {
    updateLocalSetting(
      "theme",
      theme
    );

    applyTheme(theme);
    setError("");

    try {
      const updated =
        await updateSettings({
          theme,
        });

      setSettings(
        (current) =>
          current
            ? {
                ...current,
                ...updated,
                theme,
              }
            : {
                ...updated,
                theme,
              }
      );
    } catch {
      setError(
        t(
          "settings.saveError"
        )
      );
    }
  }


  async function changeLanguage(
    language: AppLanguage
  ) {
    updateLocalSetting(
      "language",
      language
    );

    await i18n.changeLanguage(
      language
    );

    localStorage.setItem(
      "language",
      language
    );

    try {
      const updated =
        await updateSettings({
          language,
        });

      setSettings((current) =>
        current
          ? {
              ...current,
              ...updated,
            }
          : updated
      );

      setSuccess(
        t("settings.saved")
      );
    } catch {
      setError(
        t("settings.saveError")
      );
    }
  }

  if (loading) {
    return (
      <div className="auth-loading">
        <LoaderCircle
          size={20}
        />

        {t("common.loading")}
      </div>
    );
  }

  if (!settings) {
    return (
      <div className="login-error">
        {t("settings.loadError")}
      </div>
    );
  }

  return (
    <div className="settings-page-v14">
      <div className="page-heading settings-heading-v14">
        <div>
          <div className="page-eyebrow">
            {t("settings.eyebrow")}
          </div>

          <h1>
            {t("settings.title")}
          </h1>

          <p>
            {t("settings.description")}
          </p>
        </div>

        <button
          type="button"
          className="primary-button"
          disabled={saving}
          onClick={() =>
            void saveChanges()
          }
        >
          <Save size={15} />

          {saving
            ? t("common.saving")
            : t("settings.saveChanges")}
        </button>
      </div>

      {error && (
        <div
          className="login-error"
          style={{
            marginBottom: 16,
          }}
        >
          {error}
        </div>
      )}

      {success && (
        <div className="settings-success">
          {success}
        </div>
      )}

      <div className="settings-layout">
        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Palette size={20} />
            </div>

            <div>
              <h2>
                {t(
                  "settings.appearance.title"
                )}
              </h2>

              <p>
                {t(
                  "settings.appearance.description"
                )}
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.appearance.theme"
                )}
              </strong>

              <span>
                {t(
                  "settings.appearance.themeDescription"
                )}
              </span>
            </div>

            <select
              className="settings-select"
              value={settings.theme}
              onChange={(event) => {
                const theme = event.target.value as
                  | "light"
                  | "dark";

                void changeThemeV23(
                  theme
                );
              }}
            >
              <option value="dark">
                {t("common.dark")}
              </option>

              <option value="light">
                {t("common.light")}
              </option>
            </select>
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Bell size={20} />
            </div>

            <div>
              <h2>
                {t(
                  "settings.notifications.title"
                )}
              </h2>

              <p>
                {t(
                  "settings.notifications.description"
                )}
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.notifications.critical"
                )}
              </strong>

              <span>
                {t(
                  "settings.notifications.criticalDescription"
                )}
              </span>
            </div>

            <input
              className="settings-checkbox"
              type="checkbox"
              checked={
                settings.critical_alerts
              }
              onChange={(event) =>
                updateLocalSetting(
                  "critical_alerts",
                  event.target.checked
                )
              }
            />
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.notifications.agents"
                )}
              </strong>

              <span>
                {t(
                  "settings.notifications.agentsDescription"
                )}
              </span>
            </div>

            <input
              className="settings-checkbox"
              type="checkbox"
              checked={
                settings.ai_agent_events
              }
              onChange={(event) =>
                updateLocalSetting(
                  "ai_agent_events",
                  event.target.checked
                )
              }
            />
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <LockKeyhole
                size={20}
              />
            </div>

            <div>
              <h2>
                {t(
                  "settings.security.title"
                )}
              </h2>

              <p>
                {t(
                  "settings.security.description"
                )}
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.security.password"
                )}
              </strong>

              <span>
                {t(
                  "settings.security.passwordDescription"
                )}
              </span>
            </div>

            <button
              type="button"
              className="secondary-button"
              onClick={() => setShowPasswordForm((value) => !value)}
            >
              {t(
                "settings.security.changePassword"
              )}
            </button>
          </div>

          {showPasswordForm && (
            <div className="settings-form-row">
              <input
                type="password"
                placeholder={t("settings.security.currentPlaceholder")}
                value={passwords.current}
                onChange={(event) => setPasswords({ ...passwords, current: event.target.value })}
              />
              <input
                type="password"
                placeholder={t("settings.security.newPlaceholder")}
                value={passwords.next}
                onChange={(event) => setPasswords({ ...passwords, next: event.target.value })}
              />
              <button
                type="button"
                className="primary-button"
                disabled={!passwords.current || passwords.next.length < 12}
                onClick={() => void submitPasswordChange()}
              >
                {t("settings.security.changePassword")}
              </button>
            </div>
          )}

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.security.sessions"
                )}
              </strong>

              <span>
                {t(
                  "settings.security.sessionsDescription"
                )}
              </span>
            </div>

            <span className="settings-status">
              {t(
                "common.currentSession"
              )}
            </span>
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon"><Bot size={20} /></div>
            <div>
              <h2>{t("settings.integrations.agentModelTitle")}</h2>
              <p>{t("settings.integrations.agentModelDescription")}</p>
            </div>
          </div>
          <div className="settings-form-row">
            <select
              className="settings-select"
              value={llm.provider}
              onChange={(event) => {
                const provider = event.target.value as typeof llm.provider;
                setLlm({ provider, credential_id: null, model: "" });
                setModels([]);
              }}
            >
              <option value="anthropic">Anthropic</option>
            </select>
            <select
              className="settings-select"
              value={llm.credential_id ?? ""}
              onChange={(event) => setLlm({
                ...llm,
                credential_id: event.target.value ? Number(event.target.value) : null,
                model: "",
              })}
            >
              <option value="">{t("settings.integrations.projectCredential")}</option>
              {credentials.filter((item) => item.provider.toLowerCase() === llm.provider).map((item) => (
                <option key={item.id} value={item.id}>{item.name} · {item.masked_value}</option>
              ))}
            </select>
            <button type="button" className="secondary-button" onClick={() => void loadModels()}>
              {loadingModels ? t("common.loading") : t("settings.integrations.getModels")}
            </button>
            <input
              list="llm-models"
              placeholder={t("settings.integrations.modelId")}
              value={llm.model}
              onChange={(event) => setLlm({ ...llm, model: event.target.value })}
            />
            <datalist id="llm-models">
              {models.map((model) => <option key={model} value={model} />)}
            </datalist>
            {llmHealth && <div role="status" className="settings-llm-health">
              {llmHealth.status === "READY" ? t("settings.integrations.llmReady") :
               llmHealth.status === "LLM_AUTHENTICATION_FAILED" ?
                 t("settings.integrations.llmAuthError") :
               llmHealth.status === "MODEL_UNAVAILABLE" ?
                 t("settings.integrations.modelUnavailable") :
                 `LLM: ${llmHealth.status}`}
              {` · ${t("settings.integrations.credentialSource")}: ${llmHealth.credential_source === "personal" ? t("settings.integrations.personal") : t("settings.integrations.project")}`}
            </div>}
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Database size={20} />
            </div>

            <div>
              <h2>
                {t(
                  "settings.integrations.title"
                )}
              </h2>

              <p>
                {t(
                  "settings.integrations.description"
                )}
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.integrations.aiProviders"
                )}
              </strong>

              <span>
                {t(
                  "settings.integrations.aiProvidersDescription"
                )}
              </span>
            </div>

            <span className="settings-status">
              {t(
                "settings.integrations.credentialsProfile"
              )}
            </span>
          </div>
          <SatelliteProviderStatus />
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <Monitor size={20} />
            </div>

            <div>
              <h2>
                {t(
                  "settings.platform.title"
                )}
              </h2>

              <p>
                {t(
                  "settings.platform.description"
                )}
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.platform.language"
                )}
              </strong>

              <span>
                {t(
                  "settings.platform.languageDescription"
                )}
              </span>
            </div>

            <select
              className="settings-select"
              value={settings.language}
              onChange={(event) => {
                const language =
                  event.target.value as AppLanguage;

                void changeLanguage(
                  language
                );
              }}
            >
              <option value="ru">
                Русский
              </option>

              <option value="kk">
                Қазақша
              </option>

              <option value="en">
                English
              </option>
            </select>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.platform.environment"
                )}
              </strong>

              <span>
                {t(
                  "settings.platform.environmentDescription"
                )}
              </span>
            </div>

            <span className="environment-badge">
              {t(
                "common.development"
              )}
            </span>
          </div>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-header">
            <div className="settings-icon">
              <SettingsIcon
                size={20}
              />
            </div>

            <div>
              <h2>
                {t(
                  "settings.advanced.title"
                )}
              </h2>

              <p>
                {t(
                  "settings.advanced.description"
                )}
              </p>
            </div>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.advanced.backend"
                )}
              </strong>

              <span>
                {t(
                  "settings.advanced.backendDescription"
                )}
              </span>
            </div>

            <span className="environment-badge">
              localhost:8000
            </span>
          </div>

          <div className="settings-row">
            <div>
              <strong>
                {t(
                  "settings.advanced.storage"
                )}
              </strong>

              <span>
                {t(
                  "settings.advanced.storageDescription"
                )}
              </span>
            </div>

            <span className="environment-badge">
              PostgreSQL
            </span>
          </div>
        </section>
      </div>
    </div>
  );
}
