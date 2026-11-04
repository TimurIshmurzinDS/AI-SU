from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.agent_hub.routes import router
from backend.auth.dependencies import get_current_user
from backend.database.db import get_db


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=7, email="user@example.com", role="user"
    )

    def fake_db():
        yield object()

    app.dependency_overrides[get_db] = fake_db
    return TestClient(app)


def test_invalid_llm_configuration_is_sanitized():
    with (
        patch("backend.agent_hub.routes.create_thread", return_value={"id": 1}),
        patch(
            "backend.agent_hub.routes.resolve_user_runtime",
            side_effect=ValueError("secret credential detail"),
        ),
    ):
        response = _client().post(
            "/api/agent-hub/decision",
            json={"question": "Ile basin status", "model_provider": "claude"},
        )
    assert response.status_code == 400
    assert "secret credential detail" not in response.text


def test_malformed_llm_failure_does_not_leak_or_crash_api():
    with (
        patch("backend.agent_hub.routes.create_thread", return_value={"id": 1}),
        patch("backend.agent_hub.routes.resolve_user_runtime", return_value=object()),
        patch(
            "backend.agent_hub.routes.create_decision_report",
            side_effect=RuntimeError("raw provider payload"),
        ),
        patch("backend.agent_hub.routes.set_thread_title_if_default"),
    ):
        response = _client().post(
            "/api/agent-hub/decision", json={"question": "Ile basin status"}
        )
    assert response.status_code == 502
    assert response.json()["detail"] == "Decision pipeline could not complete the request."
    assert "raw provider payload" not in response.text
