import {
  Bot,
  Building2,
  KeyRound,
  Link2,
  Mail,
  ShieldCheck,
  UserRound,
} from "lucide-react";

import { useAuth } from "../auth/AuthContext";

export default function Profile() {
  const { user } = useAuth();

  return (
    <div>
      <div className="page-heading">
        <div>
          <div className="page-eyebrow">
            ACCOUNT
          </div>

          <h1>User Profile</h1>

          <p>
            Управление персональной информацией,
            интеграциями и доступом к AI Energy KZ.
          </p>
        </div>
      </div>

      <div className="profile-layout">
        <section className="panel profile-main-card">
          <div className="profile-header">
            <div className="profile-avatar-large">
              <UserRound size={28} />
            </div>

            <div>
              <h2>
                {user?.full_name || "AI Energy User"}
              </h2>

              <p>{user?.email}</p>

              <div className="profile-badges">
                <span>{user?.role}</span>

                <span className="profile-active">
                  Active
                </span>
              </div>
            </div>
          </div>

          <div className="profile-divider" />

          <div className="profile-info-grid">
            <div className="profile-info-item">
              <Mail size={17} />

              <div>
                <span>Email</span>
                <strong>
                  {user?.email || "—"}
                </strong>
              </div>
            </div>

            <div className="profile-info-item">
              <Building2 size={17} />

              <div>
                <span>Organization</span>
                <strong>
                  AI Energy Center
                </strong>
              </div>
            </div>

            <div className="profile-info-item">
              <ShieldCheck size={17} />

              <div>
                <span>Role</span>
                <strong>
                  {user?.role || "user"}
                </strong>
              </div>
            </div>

            <div className="profile-info-item">
              <UserRound size={17} />

              <div>
                <span>User ID</span>
                <strong>
                  {user?.id ?? "—"}
                </strong>
              </div>
            </div>
          </div>
        </section>

        <section className="panel profile-section-card">
          <div className="profile-section-header">
            <div>
              <h2>E-Otinish Integration</h2>

              <p>
                Связь учетной записи с системой
                электронных обращений.
              </p>
            </div>

            <Link2 size={20} />
          </div>

          <div className="integration-status-card">
            <div>
              <span>Status</span>

              <strong className="integration-disconnected">
                Not connected
              </strong>
            </div>

            <button className="primary-button">
              Connect E-Otinish
            </button>
          </div>

          <div className="integration-description">
            После подключения AI Agent сможет
            анализировать доступные обращения,
            определять категории, искать аналогичные
            случаи и формировать проекты ответов.
          </div>
        </section>

        <section className="panel profile-section-card">
          <div className="profile-section-header">
            <div>
              <h2>AI Credentials</h2>

              <p>
                API credentials для AI-провайдеров
                и будущих automation workflows.
              </p>
            </div>

            <KeyRound size={20} />
          </div>

          <div className="credential-card">
            <div className="credential-icon">
              <Bot size={19} />
            </div>

            <div className="credential-info">
              <strong>Anthropic</strong>
              <span>No credential configured</span>
            </div>

            <button className="secondary-button">
              Add
            </button>
          </div>

          <div className="credential-card">
            <div className="credential-icon">
              <Bot size={19} />
            </div>

            <div className="credential-info">
              <strong>OpenAI</strong>
              <span>No credential configured</span>
            </div>

            <button className="secondary-button">
              Add
            </button>
          </div>

          <button className="add-credential-button">
            + Add credential
          </button>
        </section>
      </div>
    </div>
  );
}