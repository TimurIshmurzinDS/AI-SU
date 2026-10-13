from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth.routes import router as auth_router
from backend.credentials.routes import router as credentials_router
from backend.database.db import Base, get_db
from backend.llm.routes import router as llm_router
from backend.settings.routes import router as settings_router

# Importing the models registers every table used by the mini application.
from backend.auth import models as _auth_models  # noqa: F401
from backend.credentials import models as _credential_models  # noqa: F401
from backend.llm import models as _llm_models  # noqa: F401
from backend.settings import models as _settings_models  # noqa: F401


def test_auth_password_settings_credentials_and_tenant_isolation():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)

    application = FastAPI()
    application.include_router(auth_router)
    application.include_router(credentials_router)
    application.include_router(settings_router)
    application.include_router(llm_router)

    def override_db():
        with testing_session() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    client = TestClient(application)

    def register_and_login(email: str) -> str:
        created = client.post(
            "/api/auth/register",
            json={"email": email, "password": "initial-password", "full_name": email},
        )
        assert created.status_code == 201
        assert "password" not in created.text
        logged_in = client.post(
            "/api/auth/login",
            json={"email": email, "password": "initial-password"},
        )
        assert logged_in.status_code == 200
        session_header = logged_in.headers["set-cookie"].lower()
        assert "ai_su_session=" in session_header
        assert "httponly" in session_header
        assert "samesite=lax" in session_header
        return logged_in.json()["access_token"]

    token_a = register_and_login("owner-a@example.com")
    assert client.cookies.get("ai_su_session")
    assert client.get("/api/auth/me").status_code == 200
    logged_out = client.post("/api/auth/logout")
    assert logged_out.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    token_b = register_and_login("owner-b@example.com")
    auth_a = {"Authorization": f"Bearer {token_a}"}
    auth_b = {"Authorization": f"Bearer {token_b}"}

    assert client.get("/api/auth/me", headers=auth_a).status_code == 200
    assert client.post(
        "/api/auth/change-password",
        headers=auth_a,
        json={"current_password": "wrong", "new_password": "replacement-password"},
    ).status_code == 400
    assert client.post(
        "/api/auth/change-password",
        headers=auth_a,
        json={"current_password": "initial-password", "new_password": "replacement-password"},
    ).status_code == 204
    assert client.post(
        "/api/auth/login",
        json={"email": "owner-a@example.com", "password": "initial-password"},
    ).status_code == 401

    settings_a = client.patch(
        "/api/settings", headers=auth_a, json={"language": "en", "theme": "light"}
    )
    assert settings_a.status_code == 200
    assert settings_a.json()["language"] == "en"
    assert client.get("/api/settings", headers=auth_b).json()["language"] == "ru"

    credential = client.post(
        "/api/credentials",
        headers=auth_a,
        json={"provider": "anthropic", "name": "personal", "secret": "sk-private-123456"},
    )
    assert credential.status_code == 201
    credential_id = credential.json()["id"]
    assert "sk-private-123456" not in credential.text
    assert "encrypted_secret" not in credential.text
    assert client.patch(
        f"/api/credentials/{credential_id}", headers=auth_b, json={"name": "stolen"}
    ).status_code == 404
    assert client.put(
        "/api/llm/preference",
        headers=auth_b,
        json={"provider": "anthropic", "model": "claude-sonnet-4-5", "credential_id": credential_id},
    ).status_code == 400
    preference = client.put(
        "/api/llm/preference",
        headers=auth_a,
        json={"provider": "anthropic", "model": "claude-sonnet-4-5", "credential_id": credential_id},
    )
    assert preference.status_code == 200
    assert preference.json()["user_id"] != 0

    with Session(engine) as session:
        assert session.execute(_auth_models.User.__table__.select()).fetchall()
