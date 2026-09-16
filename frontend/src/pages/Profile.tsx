import {
  Bot,
  Building2,
  Check,
  KeyRound,
  LoaderCircle,
  Mail,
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
  useState,
} from "react";

import type {
  FormEvent,
} from "react";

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


export default function Profile() {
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


  const loadAccountData =
    useCallback(async () => {
      setLoading(true);
      setError("");

      try {
        const [
          profileData,
          credentialData,
        ] = await Promise.all([
          getProfile(),
          getCredentials(),
        ]);

        setProfile(profileData);
        setCredentials(credentialData);

        setFullName(
          profileData.full_name ?? ""
        );

        setOrganization(
          profileData.organization ?? ""
        );

        setPosition(
          profileData.position ?? ""
        );

        setPhone(
          profileData.phone ?? ""
        );
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load account data"
        );
      } finally {
        setLoading(false);
      }
    }, []);


  useEffect(() => {
    void loadAccountData();
  }, [loadAccountData]);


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
        "Profile saved successfully."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to save profile"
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
      setError(
        "Provider, credential name and API key are required."
      );

      return;
    }

    setCredentialSaving(true);
    setError("");
    setSuccess("");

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

      setSuccess(
        "Credential encrypted and saved."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to save credential"
      );
    } finally {
      setCredentialSaving(false);
    }
  }


  function resetPasswordForm() {
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setShowPasswordForm(false);
  }


  async function handleChangePassword(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (newPassword.length < 12) {
      setError(
        "Новый пароль должен содержать не менее 12 символов."
      );
      return;
    }

    if (newPassword !== confirmPassword) {
      setError(
        "Новый пароль и подтверждение не совпадают."
      );
      return;
    }

    if (currentPassword === newPassword) {
      setError(
        "Новый пароль должен отличаться от текущего."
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
      setSuccess(
        "Пароль успешно изменён."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Не удалось изменить пароль."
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
        "Delete this credential?"
      );

    if (!confirmed) {
      return;
    }

    setError("");
    setSuccess("");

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

      setSuccess(
        "Credential deleted."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to delete credential"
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
  }


  if (loading) {
    return (
      <div className="auth-loading">
        <LoaderCircle
          size={20}
          className="spin"
        />

        Loading profile...
      </div>
    );
  }


  return (
    <div>
      <div className="page-heading">
        <div>
          <div className="page-eyebrow">
            ACCOUNT
          </div>

          <h1>
            User Profile
          </h1>

          <p>
            Управление персональной
            информацией, интеграциями
            и доступом к AI Energy KZ.
          </p>
        </div>
      </div>


      {error && (
        <div className="login-error">
          {error}
        </div>
      )}

      {success && (
        <div
          style={{
            marginBottom: 16,
            padding: 12,
            borderRadius: 8,
            border:
              "1px solid var(--border)",
            color: "var(--accent)",
            background:
              "var(--accent-soft)",
            fontSize: 10,
          }}
        >
          <Check
            size={14}
            style={{
              verticalAlign: "middle",
              marginRight: 6,
            }}
          />

          {success}
        </div>
      )}


      <div className="profile-layout">

        {/* ===================================================
            PROFILE DATA
            =================================================== */}

        <section className="panel profile-main-card">

          <div
            className="profile-section-header"
          >
            <div className="profile-header">
              <div
                className="profile-avatar-large"
              >
                <UserRound size={28} />
              </div>

              <div>
                <h2>
                  {profile?.full_name ||
                    "AI Energy User"}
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
                      ? "Active"
                      : "Inactive"}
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
                Edit profile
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
                <Mail size={17} />

                <div>
                  <span>Email</span>

                  <strong>
                    {profile?.email || "вЂ”"}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <Building2 size={17} />

                <div>
                  <span>
                    Organization
                  </span>

                  <strong>
                    {profile?.organization ||
                      "Not specified"}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <ShieldCheck size={17} />

                <div>
                  <span>Role</span>

                  <strong>
                    {profile?.role ||
                      "user"}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <UserRound size={17} />

                <div>
                  <span>
                    Position
                  </span>

                  <strong>
                    {profile?.position ||
                      "Not specified"}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <Phone size={17} />

                <div>
                  <span>Phone</span>

                  <strong>
                    {profile?.phone ||
                      "Not specified"}
                  </strong>
                </div>
              </div>


              <div
                className="profile-info-item"
              >
                <KeyRound size={17} />

                <div>
                  <span>User ID</span>

                  <strong>
                    {profile?.id ?? "вЂ”"}
                  </strong>
                </div>
              </div>
            </div>
          ) : (
            <form
              onSubmit={handleSaveProfile}
              style={{
                display: "grid",
                gap: 14,
              }}
            >
              <label>
                <span>
                  Full name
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
                    placeholder="Full name"
                  />
                </div>
              </label>


              <label>
                <span>
                  Organization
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
                    placeholder="Organization"
                  />
                </div>
              </label>


              <label>
                <span>
                  Position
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
                    placeholder="Position"
                  />
                </div>
              </label>


              <label>
                <span>
                  Phone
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
                    ? "Saving..."
                    : "Save"}
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  onClick={cancelEditing}
                  disabled={saving}
                >
                  <X size={15} />
                  Cancel
                </button>
              </div>
            </form>
          )}


          <div className="profile-divider" />


          <div
            className="profile-section-header"
          >
            <div>
              <h2>
                Безопасность
              </h2>

              <p>
                Изменение пароля вашей
                учётной записи.
              </p>
            </div>

            {!showPasswordForm ? (
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setError("");
                  setSuccess("");
                  setShowPasswordForm(true);
                }}
              >
                <KeyRound size={14} />
                Сменить пароль
              </button>
            ) : (
              <KeyRound size={20} />
            )}
          </div>


          {showPasswordForm && (
            <form
              onSubmit={handleChangePassword}
              className="profile-password-form"
            >
              <label>
                <span>
                  Текущий пароль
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
                    placeholder="Введите текущий пароль"
                  />
                </div>
              </label>


              <label>
                <span>
                  Новый пароль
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
                    placeholder="Минимум 12 символов"
                  />
                </div>
              </label>


              <label>
                <span>
                  Подтвердите новый пароль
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
                    placeholder="Повторите новый пароль"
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
                    ? "Сохранение..."
                    : "Сохранить пароль"}
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  onClick={resetPasswordForm}
                  disabled={passwordSaving}
                >
                  <X size={15} />
                  Отмена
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
        >
          <div
            className="profile-section-header"
          >
            <div>
              <h2>
                AI Credentials
              </h2>

              <p>
                Зашифрованные API credentials
                для AI-провайдеров
                и будущих workflows.
              </p>
            </div>

            <KeyRound size={20} />
          </div>


          {credentials.length === 0 && (
            <div
              className="integration-description"
              style={{
                marginTop: 20,
              }}
            >
              No credentials configured.
            </div>
          )}


          {credentials.map(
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
                    {" В· "}
                    {credential.masked_value}
                  </span>
                </div>

                <button
                  type="button"
                  className="secondary-button"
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


          {!showCredentialForm ? (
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
              Add credential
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
                  Provider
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

                  <option
                    value="openai"
                  >
                    OpenAI
                  </option>

                  <option
                    value="google"
                  >
                    Google Gemini
                  </option>

                  <option
                    value="openrouter"
                  >
                    OpenRouter
                  </option>

                  <option
                    value="other"
                  >
                    Other
                  </option>
                </select>
              </label>


              <label>
                <span>
                  Credential name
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
                    placeholder="Claude Production"
                  />
                </div>
              </label>


              <label>
                <span>
                  API key / secret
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
                    placeholder="sk-..."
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
                    ? "Encrypting..."
                    : "Save credential"}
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
                  }}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

        </section>

      </div>
    </div>
  );
}
