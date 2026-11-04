import {
  Bot,
  Building2,
  Check,
  KeyRound,
  LoaderCircle,
  Pencil,
  Phone,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  UserRound,
  X,
} from "lucide-react";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import type {
  FormEvent,
} from "react";

import {
  useTranslation,
} from "react-i18next";

import {
  changePassword,
  createCredential,
  deleteCredential,
  getCredentials,
  getProfile,
  updateProfile,
} from "../api/account";

import type {
  Credential,
  ProfileData,
} from "../api/account";

import {
  useAuth,
} from "../auth/AuthContext";

import "./Profile.css";


export default function Profile() {
  const { t, i18n } = useTranslation();
  const i18nRef = useRef(i18n);
  i18nRef.current = i18n;

  const {
    refreshUser,
  } = useAuth();

  const [
    profile,
    setProfile,
  ] = useState<ProfileData | null>(null);

  const [
    credentials,
    setCredentials,
  ] = useState<Credential[]>([]);

  const [
    loading,
    setLoading,
  ] = useState(true);

  const [
    saving,
    setSaving,
  ] = useState(false);

  const [
    error,
    setError,
  ] = useState("");

  const [
    success,
    setSuccess,
  ] = useState("");

  const [credentialLoading, setCredentialLoading] = useState(true);
  const [credentialLoadError, setCredentialLoadError] = useState("");
  const [credentialError, setCredentialError] = useState("");
  const [credentialSuccess, setCredentialSuccess] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [passwordSuccess, setPasswordSuccess] = useState("");

  const [
    editMode,
    setEditMode,
  ] = useState(false);

  const [
    fullName,
    setFullName,
  ] = useState("");

  const [
    organization,
    setOrganization,
  ] = useState("");

  const [
    position,
    setPosition,
  ] = useState("");

  const [
    phone,
    setPhone,
  ] = useState("");

  const [
    showCredentialForm,
    setShowCredentialForm,
  ] = useState(false);

  const [
    credentialProvider,
    setCredentialProvider,
  ] = useState("anthropic");

  const [
    credentialName,
    setCredentialName,
  ] = useState("");

  const [
    credentialSecret,
    setCredentialSecret,
  ] = useState("");

  const [
    credentialSaving,
    setCredentialSaving,
  ] = useState(false);

  const [
    showPasswordForm,
    setShowPasswordForm,
  ] = useState(false);

  const [
    currentPassword,
    setCurrentPassword,
  ] = useState("");

  const [
    newPassword,
    setNewPassword,
  ] = useState("");

  const [
    confirmPassword,
    setConfirmPassword,
  ] = useState("");

  const [
    passwordSaving,
    setPasswordSaving,
  ] = useState(false);


  const loadAccountData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const profileData = await getProfile();
      setProfile(profileData);
      setFullName(profileData.full_name ?? "");
      setOrganization(profileData.organization ?? "");
      setPosition(profileData.position ?? "");
      setPhone(profileData.phone ?? "");
    } catch (err) {
      setError(err instanceof Error ? err.message : i18nRef.current.t("profile.loadError"));
    } finally {
      setLoading(false);
    }
  }, []);

  const loadCredentialData = useCallback(async () => {
    setCredentialLoading(true);
    setCredentialLoadError("");
    try {
      setCredentials(await getCredentials());
    } catch (err) {
      setCredentialLoadError(err instanceof Error ? err.message : i18nRef.current.t("profile.credentials.loadError"));
    } finally {
      setCredentialLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAccountData();
    void loadCredentialData();
  }, [loadAccountData, loadCredentialData]);


  async function handleSaveProfile(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const updated =
        await updateProfile({
          full_name:
            fullName.trim() || null,

          organization:
            organization.trim() || null,

          position:
            position.trim() || null,

          phone:
            phone.trim() || null,
        });

      setProfile(updated);
      setEditMode(false);

      await refreshUser();

      setSuccess(
        t("profile.saveSuccess")
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("profile.saveError")
      );
    } finally {
      setSaving(false);
    }
  }


  async function handleAddCredential(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (
      !credentialProvider.trim() ||
      !credentialName.trim() ||
      !credentialSecret.trim()
    ) {
      setCredentialError(
        t("profile.credentials.required")
      );

      return;
    }

    setCredentialSaving(true);
    setCredentialError("");
    setCredentialSuccess("");

    try {
      const credential =
        await createCredential({
          provider:
            credentialProvider.trim(),

          name:
            credentialName.trim(),

          secret:
            credentialSecret.trim(),
        });

      setCredentials(
        (current) => [
          credential,
          ...current,
        ]
      );

      setCredentialName("");
      setCredentialSecret("");
      setShowCredentialForm(false);

      setCredentialSuccess(
        t("profile.credentials.saved")
      );
    } catch (err) {
      setCredentialError(
        err instanceof Error
          ? err.message
          : t("profile.credentials.saveError")
      );
    } finally {
      setCredentialSaving(false);
    }
  }


  function resetPasswordForm() {
    setPasswordError("");
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setShowPasswordForm(false);
  }


  async function handleChangePassword(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();
    setPasswordError("");
    setPasswordSuccess("");

    if (newPassword.length < 12) {
      setPasswordError(
        t("profile.security.tooShort")
      );
      return;
    }

    if (newPassword !== confirmPassword) {
      setPasswordError(
        t("profile.security.mismatch")
      );
      return;
    }

    if (currentPassword === newPassword) {
      setPasswordError(
        t("profile.security.same")
      );
      return;
    }

    setPasswordSaving(true);

    try {
      await changePassword(
        currentPassword,
        newPassword
      );

      resetPasswordForm();
      setPasswordSuccess(
        t("profile.security.changed")
      );
    } catch (err) {
      setPasswordError(
        err instanceof Error
          ? err.message
          : t("profile.security.changeError")
      );
    } finally {
      setPasswordSaving(false);
    }
  }


  async function handleDeleteCredential(
    credentialId: number
  ) {
    const confirmed =
      window.confirm(
        t("profile.credentials.deleteConfirm")
      );

    if (!confirmed) {
      return;
    }

    setCredentialError("");
    setCredentialSuccess("");

    try {
      await deleteCredential(
        credentialId
      );

      setCredentials(
        (current) =>
          current.filter(
            (item) =>
              item.id !== credentialId
          )
      );

      setCredentialSuccess(
        t("profile.credentials.deleted")
      );
    } catch (err) {
      setCredentialError(
        err instanceof Error
          ? err.message
          : t("profile.credentials.deleteError")
      );
    }
  }


  function cancelEditing() {
    if (!profile) {
      return;
    }

    setFullName(
      profile.full_name ?? ""
    );

    setOrganization(
      profile.organization ?? ""
    );

    setPosition(
      profile.position ?? ""
    );

    setPhone(
      profile.phone ?? ""
    );

    setEditMode(false);
    setError("");
  }


  if (loading) {
    return (
      <div className="auth-loading">
        <LoaderCircle
          size={20}
          className="spin"
        />

        {t("profile.loading")}
      </div>
    );
  }


  if (!profile) {
    const language = (i18n.resolvedLanguage || i18n.language || "ru").slice(0, 2);
    const retry = language === "kk" ? "Қайта көру" : language === "en" ? "Try again" : "Повторить";
    return <div className="hydro-profile-page"><div className="profile-load-error" role="alert"><p>{error}</p><button type="button" className="secondary-button" onClick={() => void loadAccountData()}>{retry}</button></div></div>;
  }

  const initials = profile.full_name?.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toLocaleUpperCase() || profile.email.charAt(0).toLocaleUpperCase();
  return (
    <div className="hydro-profile-page">
      <div className="page-heading">
        <div>
          <h1>
            {t("profile.title")}
          </h1>

          <p>
            {t("profile.description")}
          </p>
        </div>
      </div>


      <div className="profile-layout">
        <nav className="profile-section-nav" aria-label={t("profile.title")}>
          <a href="#profile-details"><UserRound size={18} />{t("profile.title")}</a>
          <a href="#profile-security"><ShieldCheck size={18} />{t("profile.security.title")}</a>
          <a href="#profile-credentials"><KeyRound size={18} />{t("profile.credentials.title")}</a>
        </nav>

        {/* ===================================================
            PROFILE DATA
            =================================================== */}

        <section className="panel profile-main-card" id="profile-details">
          {error && <div className="profile-feedback profile-feedback-error" role="alert">{error}</div>}
          {success && <div className="profile-feedback profile-success" role="status"><Check size={15} />{success}</div>}

          <div
            className="profile-section-header"
          >
            <div className="profile-header">
              <div
                className="profile-avatar-large"
              >
                <span aria-hidden="true">{initials}</span>
              </div>

              <div>
                <h2>
                  {profile?.full_name ||
                    t("profile.defaultUser")}
                </h2>

                <p>
                  {profile?.email}
                </p>

                <div
                  className="profile-badges"
                >
                  <span>
                    {profile?.role}
                  </span>

                  <span
                    className="profile-active"
                  >
                    {profile?.is_active
                      ? t("common.active")
                      : t("common.inactive")}
                  </span>
                </div>
              </div>
            </div>

            {!editMode && (
              <button
                type="button"
                className="secondary-button"
                onClick={() =>
                  setEditMode(true)
                }
              >
                <Pencil size={14} />
                {t("profile.editProfile")}
              </button>
            )}
          </div>


          <div className="profile-divider" />


          {!editMode ? (
            <div
              className="profile-info-grid"
            >
              <div
                className="profile-info-item"
              >
                <Building2 size={17} />

                <div>
                  <span>
                    {t("profile.organization")}
                  </span>

                  <strong>
                    {profile?.organization ||
                      t("common.notSpecified")}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <UserRound size={17} />

                <div>
                  <span>
                    {t("profile.position")}
                  </span>

                  <strong>
                    {profile?.position ||
                      t("common.notSpecified")}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <Phone size={17} />

                <div>
                  <span>{t("profile.phone")}</span>

                  <strong>
                    {profile?.phone ||
                      t("common.notSpecified")}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <KeyRound size={17} />

                <div>
                  <span>{t("profile.userId")}</span>

                  <strong>
                    {profile?.id ?? "—"}
                  </strong>
                </div>
              </div>
            </div>
          ) : (
            <form
              onSubmit={handleSaveProfile}
              className="profile-edit-form"
            >
              <label>
                <span>
                  {t("profile.fullName")}
                </span>

                <div
                  className="login-input"
                >
                  <UserRound size={17} />

                  <input
                    value={fullName}
                    onChange={(event) =>
                      setFullName(
                        event.target.value
                      )
                    }
                    placeholder={t("profile.fullName")}
                  />
                </div>
              </label>


              <label>
                <span>
                  {t("profile.organization")}
                </span>

                <div
                  className="login-input"
                >
                  <Building2 size={17} />

                  <input
                    value={organization}
                    onChange={(event) =>
                      setOrganization(
                        event.target.value
                      )
                    }
                    placeholder={t("profile.organization")}
                  />
                </div>
              </label>


              <label>
                <span>
                  {t("profile.position")}
                </span>

                <div
                  className="login-input"
                >
                  <ShieldCheck size={17} />

                  <input
                    value={position}
                    onChange={(event) =>
                      setPosition(
                        event.target.value
                      )
                    }
                    placeholder={t("profile.position")}
                  />
                </div>
              </label>


              <label>
                <span>
                  {t("profile.phone")}
                </span>

                <div
                  className="login-input"
                >
                  <Phone size={17} />

                  <input
                    value={phone}
                    onChange={(event) =>
                      setPhone(
                        event.target.value
                      )
                    }
                    placeholder="+7..."
                  />
                </div>
              </label>


              <div
                style={{
                  display: "flex",
                  gap: 8,
                  marginTop: 4,
                }}
              >
                <button
                  type="submit"
                  className="primary-button"
                  disabled={saving}
                >
                  <Save size={15} />

                  {saving
                    ? t("common.saving")
                    : t("common.save")}
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  onClick={cancelEditing}
                  disabled={saving}
                >
                  <X size={15} />
                  {t("common.cancel")}
                </button>
              </div>
            </form>
          )}


          <div className="profile-divider" />


          <div
            className="profile-section-header profile-security-header"
            id="profile-security"
          >
            <div>
              <h2>
                {t("profile.security.title")}
              </h2>

              <p>
                {t("profile.security.description")}
              </p>
            </div>

            {!showPasswordForm ? (
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setPasswordError("");
                  setPasswordSuccess("");
                  setShowPasswordForm(true);
                }}
              >
                <KeyRound size={14} />
                {t("profile.security.change")}
              </button>
            ) : (
              <KeyRound size={20} />
            )}
          </div>


          {passwordError && <div className="profile-feedback profile-feedback-error" role="alert">{passwordError}</div>}
          {passwordSuccess && <div className="profile-feedback profile-success" role="status"><Check size={15} />{passwordSuccess}</div>}
          {showPasswordForm && (
            <form
              onSubmit={handleChangePassword}
              className="profile-password-form"
            >
              <label>
                <span>
                  {t("profile.security.current")}
                </span>

                <div className="login-input">
                  <KeyRound size={17} />

                  <input
                    type="password"
                    value={currentPassword}
                    onChange={(event) =>
                      setCurrentPassword(
                        event.target.value
                      )
                    }
                    autoComplete="current-password"
                    required
                    maxLength={128}
                    placeholder={t("profile.security.currentPlaceholder")}
                  />
                </div>
              </label>


              <label>
                <span>
                  {t("profile.security.next")}
                </span>

                <div className="login-input">
                  <ShieldCheck size={17} />

                  <input
                    type="password"
                    value={newPassword}
                    onChange={(event) =>
                      setNewPassword(
                        event.target.value
                      )
                    }
                    autoComplete="new-password"
                    required
                    minLength={12}
                    maxLength={128}
                    placeholder={t("profile.security.nextPlaceholder")}
                  />
                </div>
              </label>


              <label>
                <span>
                  {t("profile.security.confirm")}
                </span>

                <div className="login-input">
                  <ShieldCheck size={17} />

                  <input
                    type="password"
                    value={confirmPassword}
                    onChange={(event) =>
                      setConfirmPassword(
                        event.target.value
                      )
                    }
                    autoComplete="new-password"
                    required
                    minLength={12}
                    maxLength={128}
                    placeholder={t("profile.security.confirmPlaceholder")}
                  />
                </div>
              </label>


              <div
                className="profile-password-actions"
              >
                <button
                  type="submit"
                  className="primary-button"
                  disabled={passwordSaving}
                >
                  {passwordSaving ? (
                    <LoaderCircle
                      size={15}
                      className="spin"
                    />
                  ) : (
                    <Save size={15} />
                  )}

                  {passwordSaving
                    ? t("common.saving")
                    : t("profile.security.save")}
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  onClick={resetPasswordForm}
                  disabled={passwordSaving}
                >
                  <X size={15} />
                  {t("common.cancel")}
                </button>
              </div>
            </form>
          )}

        </section>


        {/* ===================================================
            AI CREDENTIALS
            =================================================== */}

        <section
          className="panel profile-section-card"
          id="profile-credentials"
        >
          <div
            className="profile-section-header"
          >
            <div>
              <h2>
                {t("profile.credentials.title")}
              </h2>

              <p>
                {t("profile.credentials.description")}
              </p>
            </div>

          </div>


          {credentialLoading && <div className="profile-feedback" role="status">{t("profile.credentials.loading")}</div>}
          {credentialLoadError && <div className="profile-feedback profile-feedback-error" role="alert">{credentialLoadError} <button type="button" className="secondary-button" onClick={() => void loadCredentialData()}>{t("profile.credentials.retry")}</button></div>}
          {credentialError && <div className="profile-feedback profile-feedback-error" role="alert">{credentialError}</div>}
          {credentialSuccess && <div className="profile-feedback profile-success" role="status"><Check size={15} />{credentialSuccess}</div>}
          {!credentialLoading && !credentialLoadError && credentials.length === 0 && (
            <div
              className="integration-description"
              style={{
                marginTop: 20,
              }}
            >
              {t("profile.credentials.empty")}
            </div>
          )}


          {!credentialLoading && !credentialLoadError && credentials.map(
            (credential) => (
              <div
                className="credential-card"
                key={credential.id}
              >
                <div
                  className="credential-icon"
                >
                  <Bot size={19} />
                </div>

                <div
                  className="credential-info"
                >
                  <strong>
                    {credential.name}
                  </strong>

                  <span>
                    {credential.provider}
                    {" · "}
                    {credential.masked_value}
                  </span>
                </div>

                <button
                  type="button"
                  className="secondary-button credential-delete"
                  aria-label={`${t("common.delete")} ${credential.name}`}
                  onClick={() =>
                    void handleDeleteCredential(
                      credential.id
                    )
                  }
                >
                  <Trash2 size={14} />
                </button>
              </div>
            )
          )}


          {!credentialLoading && !credentialLoadError && (!showCredentialForm ? (
            <button
              type="button"
              className="add-credential-button"
              onClick={() =>
                setShowCredentialForm(
                  true
                )
              }
            >
              <Plus size={14} />
              {t("profile.credentials.add")}
            </button>
          ) : (
            <form
              onSubmit={
                handleAddCredential
              }
              style={{
                marginTop: 16,
                display: "grid",
                gap: 11,
              }}
            >
              <label>
                <span>
                  {t("profile.credentials.provider")}
                </span>

                <select
                  className="settings-select"
                  style={{
                    width: "100%",
                    marginTop: 6,
                  }}
                  value={
                    credentialProvider
                  }
                  onChange={(event) =>
                    setCredentialProvider(
                      event.target.value
                    )
                  }
                >
                  <option
                    value="anthropic"
                  >
                    Anthropic
                  </option>

                </select>
              </label>


              <label>
                <span>
                  {t("profile.credentials.name")}
                </span>

                <div
                  className="login-input"
                >
                  <KeyRound size={16} />

                  <input
                    value={
                      credentialName
                    }
                    onChange={(event) =>
                      setCredentialName(
                        event.target.value
                      )
                    }
                    placeholder={t("profile.credentials.namePlaceholder")}
                  />
                </div>
              </label>


              <label>
                <span>
                  {t("profile.credentials.secret")}
                </span>

                <div
                  className="login-input"
                >
                  <ShieldCheck
                    size={16}
                  />

                  <input
                    type="password"
                    value={
                      credentialSecret
                    }
                    onChange={(event) =>
                      setCredentialSecret(
                        event.target.value
                      )
                    }
                    autoComplete="off"
                    placeholder={t("profile.credentials.secretPlaceholder")}
                  />
                </div>
              </label>


              <div
                style={{
                  display: "flex",
                  gap: 8,
                }}
              >
                <button
                  type="submit"
                  className="primary-button"
                  disabled={
                    credentialSaving
                  }
                >
                  <Save size={14} />

                  {credentialSaving
                    ? t("profile.credentials.encrypting")
                    : t("profile.credentials.save")}
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setShowCredentialForm(
                      false
                    );

                    setCredentialSecret(
                      ""
                    );
                    setCredentialError("");
                  }}
                >
                  {t("common.cancel")}
                </button>
              </div>
            </form>
          ))}

        </section>

      </div>
    </div>
  );
}
