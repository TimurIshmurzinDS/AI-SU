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
