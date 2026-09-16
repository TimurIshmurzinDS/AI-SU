import httpx

from backend.llm import routes


def test_health_reports_auth_failure_without_exposing_project_key(monkeypatch):
    preference = type("Preference", (), {
        "provider": "anthropic", "model": "claude-test", "credential_id": None,
    })()
    db = type("Database", (), {"scalar": lambda self, query: preference})()
    user = type("User", (), {"id": 1})()
    monkeypatch.setattr(routes, "owned_credential", lambda *args: None)
    monkeypatch.setattr(routes, "project_anthropic_key", lambda: "private-test-key")

    def reject(provider, secret):
        assert provider == "anthropic" and secret == "private-test-key"
        response = httpx.Response(401, request=httpx.Request("GET", "https://api.anthropic.com/v1/models"))
        raise httpx.HTTPStatusError("invalid", request=response.request, response=response)

    monkeypatch.setattr(routes, "list_provider_models", reject)
    result = routes.health(current_user=user, db=db)
    assert result["status"] == "LLM_AUTHENTICATION_FAILED"
    assert result["credential_source"] == "project_env"
    assert "private-test-key" not in str(result)


def test_health_separates_valid_key_from_unavailable_model(monkeypatch):
    preference = type("Preference", (), {
        "provider": "anthropic", "model": "claude-old", "credential_id": None,
    })()
    db = type("Database", (), {"scalar": lambda self, query: preference})()
    user = type("User", (), {"id": 1})()
    monkeypatch.setattr(routes, "owned_credential", lambda *args: None)
    monkeypatch.setattr(routes, "project_anthropic_key", lambda: "private-test-key")
    monkeypatch.setattr(routes, "list_provider_models", lambda provider, secret: ["claude-current"])

    result = routes.health(current_user=user, db=db)
    assert result["status"] == "MODEL_UNAVAILABLE"
    assert result["credential_present"] is True
    assert result["model_available"] is False
