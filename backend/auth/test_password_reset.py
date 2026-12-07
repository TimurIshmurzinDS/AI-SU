from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth.models import PasswordResetToken
from backend.auth.routes import router as auth_router
from backend.database.db import Base, get_db


def test_password_reset_is_one_time_and_does_not_store_raw_token(monkeypatch):
    monkeypatch.setenv("PASSWORD_RESET_DEV_MODE", "true")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)

    application = FastAPI()
    application.include_router(auth_router)

    def override_db():
        with testing_session() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    client = TestClient(application)

    assert client.post(
        "/api/auth/register",
        json={
            "email": "recover@example.com",
            "password": "initial-password",
            "full_name": "Recovery Test",
        },
    ).status_code == 201

    response = client.post(
        "/api/auth/forgot-password",
        json={"email": "recover@example.com"},
    )
    assert response.status_code == 202
    reset_url = response.json()["development_reset_url"]
    token = parse_qs(urlsplit(reset_url).query)["token"][0]

    with Session(engine) as session:
        stored = session.scalar(select(PasswordResetToken))
        assert stored is not None
        assert stored.token_hash != token
        assert len(stored.token_hash) == 64

    changed = client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "replacement-password"},
    )
    assert changed.status_code == 200
    assert client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "another-replacement"},
    ).status_code == 400
    assert client.post(
        "/api/auth/login",
        json={"email": "recover@example.com", "password": "initial-password"},
    ).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": "recover@example.com", "password": "replacement-password"},
    ).status_code == 200


def test_unknown_email_gets_same_neutral_response_shape(monkeypatch):
    monkeypatch.setenv("PASSWORD_RESET_DEV_MODE", "true")
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine)
    Base.metadata.create_all(engine)
    application = FastAPI()
    application.include_router(auth_router)

    def override_db():
        with testing_session() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    response = TestClient(application).post(
        "/api/auth/forgot-password",
        json={"email": "missing@example.com"},
    )
    assert response.status_code == 202
    assert response.json()["message"].startswith("If an account")
    assert response.json()["development_reset_url"].startswith(
        "http://localhost:5173/reset-password?token="
    )


def test_first_registered_user_becomes_admin_and_second_is_user(monkeypatch):
    monkeypatch.setenv("REGISTRATION_ENABLED", "true")
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    application = FastAPI()
    application.include_router(auth_router)

    def override_db():
        with testing_session() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    client = TestClient(application)

    first = client.post(
        "/api/auth/register",
        json={"email": "first@example.com", "password": "first-password", "full_name": "First"},
    )
    assert first.status_code == 201
    assert first.json()["role"] == "admin"

    second = client.post(
        "/api/auth/register",
        json={"email": "second@example.com", "password": "second-password", "full_name": "Second"},
    )
    assert second.status_code == 201
    assert second.json()["role"] == "user"


def test_reset_token_validation_and_smtp_delivery(monkeypatch):
    monkeypatch.delenv("PASSWORD_RESET_DEV_MODE", raising=False)
    monkeypatch.setenv("FRONTEND_URL", "https://aisu.space")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_FROM", "noreply@aisu.space")
    monkeypatch.setenv("SMTP_USERNAME", "mailer")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")

    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port
            self.started_tls = False
            self.logged_in = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            self.started_tls = True

        def login(self, user, pwd):
            self.logged_in = True

        def send_message(self, msg):
            sent_messages.append(msg)

    import backend.auth.password_reset as pr_module
    monkeypatch.setattr(pr_module.smtplib, "SMTP", FakeSMTP)

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    application = FastAPI()
    application.include_router(auth_router)

    def override_db():
        with testing_session() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    client = TestClient(application)

    cfg = client.get("/api/auth/config")
    assert cfg.status_code == 200
    assert cfg.json()["registration_enabled"] is True
    assert cfg.json()["password_reset_available"] is True
    assert cfg.json()["password_reset_mode"] == "smtp"

    assert client.post(
        "/api/auth/register",
        json={"email": "smtp-user@example.com", "password": "initial-password"},
    ).status_code == 201

    forgot = client.post("/api/auth/forgot-password", json={"email": "smtp-user@example.com"})
    assert forgot.status_code == 202
    assert forgot.json()["development_reset_url"] is None
    assert len(sent_messages) == 1
    body = sent_messages[0].get_body(preferencelist=("plain",)).get_content()
    assert "https://aisu.space/reset-password?token=" in body
    token = body.split("token=", 1)[1].split()[0]

    assert client.get("/api/auth/reset-password/validate", params={"token": token}).json() == {"valid": True}
    assert client.get("/api/auth/reset-password/validate", params={"token": "x" * 40}).json() == {"valid": False}

    assert client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "new-secure-password-123"},
    ).status_code == 200
    assert client.get("/api/auth/reset-password/validate", params={"token": token}).json() == {"valid": False}
