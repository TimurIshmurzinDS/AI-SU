import {
  Bot,
  Building2,
  Check,
  KeyRound,
  Link2,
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
  createCredential,
  deleteCredential,
  getCredentials,
  getIntegrations,
  getProfile,
  initializeEOtinish,
  updateProfile,
} from "../api/account";

import type {
  Credential,
  Integration,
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
    integrations,
    setIntegrations,
  ] = useState<Integration[]>([]);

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


  const loadAccountData =
    useCallback(async () => {
      setLoading(true);
      setError("");

      try {
        const [
          profileData,
          credentialData,
          integrationData,
        ] = await Promise.all([
          getProfile(),
          getCredentials(),
          getIntegrations(),
        ]);

        setProfile(profileData);
        setCredentials(credentialData);
        setIntegrations(integrationData);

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


  async function handleInitializeEOtinish() {
    setError("");
    setSuccess("");

    try {
      const integration =
        await initializeEOtinish();

      setIntegrations(
        (current) => {
          const filtered =
            current.filter(
              (item) =>
                item.provider !==
                "e_otinish"
            );

          return [
            integration,
            ...filtered,
          ];
        }
      );

      setSuccess(
        "E-Otinish integration record initialized. Real API connection will be added later."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to initialize E-Otinish"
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


  const eOtinish =
    integrations.find(
      (item) =>
        item.provider === "e_otinish"
    );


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

        </section>


        {/* ===================================================
            E-OTINISH
            =================================================== */}

        <section
          className="panel profile-section-card"
        >
          <div
            className="profile-section-header"
          >
            <div>
              <h2>
                E-Otinish Integration
              </h2>

              <p>
                Связь учетной записи
                с системой электронных
                обращений.
              </p>
            </div>

            <Link2 size={20} />
          </div>


          <div
            className="integration-status-card"
          >
            <div>
              <span>Status</span>

              <strong
                className={
                  eOtinish?.status ===
                  "connected"
                    ? "profile-active"
                    : "integration-disconnected"
                }
              >
                {eOtinish?.status ??
                  "Not initialized"}
              </strong>
            </div>

            {!eOtinish && (
              <button
                type="button"
                className="primary-button"
                onClick={
                  handleInitializeEOtinish
                }
              >
                Initialize
              </button>
            )}
          </div>


          <div
            className="integration-description"
          >
            Сейчас backend хранит состояние
            интеграции в PostgreSQL.
            Реальное подключение к API
            E-Otinish будет реализовано
            отдельно после определения
            доступного способа авторизации.
          </div>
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
