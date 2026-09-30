from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.analytics.routes import router as analytics_router
from backend.auth.routes import router as auth_router
from backend.database.db import Base, get_db
from backend.auth import models as _auth_models  # noqa: F401
from backend.settings import models as _settings_models  # noqa: F401


def _visual(index: int) -> dict:
    return {
        "id": f"visual-{index}",
        "title": f"Chart {index}",
        "dataset": "fact_observation",
        "chartType": "line",
        "xField": "observed_at",
        "yField": "value",
        "groupField": "station_entity_id",
        "aggregation": "avg",
        "limit": 250,
    }


def test_dashboard_survives_logout_login_and_is_tenant_isolated():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    application = FastAPI()
    application.include_router(auth_router)
    application.include_router(analytics_router)

    def override_db():
        with testing_session() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    client = TestClient(application)

    def token(email: str, register: bool = False) -> str:
        if register:
            response = client.post(
                "/api/auth/register",
                json={"email": email, "password": "secure-password", "full_name": email},
            )
            assert response.status_code == 201
        response = client.post(
            "/api/auth/login",
            json={"email": email, "password": "secure-password"},
        )
        assert response.status_code == 200
        return response.json()["access_token"]

    owner_token = token("dashboard-owner@example.com", register=True)
    other_token = token("dashboard-other@example.com", register=True)
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}

    initial = client.get("/api/analytics/dashboard", headers=owner_headers)
    assert initial.status_code == 200
    assert initial.json() == {"version": 1, "initialized": False, "visuals": []}

    saved = client.put(
        "/api/analytics/dashboard",
        headers=owner_headers,
        json={"version": 1, "visuals": [_visual(index) for index in range(4)]},
    )
    assert saved.status_code == 200
    assert saved.json()["initialized"] is True
    assert len(saved.json()["visuals"]) == 4

    assert client.get("/api/analytics/dashboard", headers=other_headers).json() == {
        "version": 1,
        "initialized": False,
        "visuals": [],
    }

    relogged_headers = {
        "Authorization": f"Bearer {token('dashboard-owner@example.com')}"
    }
    restored = client.get("/api/analytics/dashboard", headers=relogged_headers)
    assert restored.status_code == 200
    assert restored.json()["initialized"] is True
    assert [visual["id"] for visual in restored.json()["visuals"]] == [
        "visual-0", "visual-1", "visual-2", "visual-3"
    ]

    cleared = client.put(
        "/api/analytics/dashboard",
        headers=relogged_headers,
        json={"version": 1, "visuals": []},
    )
    assert cleared.status_code == 200
    assert cleared.json() == {"version": 1, "initialized": True, "visuals": []}

    oversized = client.put(
        "/api/analytics/dashboard",
        headers=relogged_headers,
        json={"version": 1, "visuals": [_visual(index) for index in range(21)]},
    )
    assert oversized.status_code == 422

    visual_with_runtime_data = _visual(99) | {"result": {"rows": ["must-not-persist"]}}
    rejected_runtime_data = client.put(
        "/api/analytics/dashboard",
        headers=relogged_headers,
        json={"version": 1, "visuals": [visual_with_runtime_data]},
    )
    assert rejected_runtime_data.status_code == 422
