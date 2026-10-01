from unittest.mock import Mock, patch

import pytest

from backend.llm.service import list_provider_models


def test_anthropic_catalog_keeps_only_claude_models():
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "data": [
            {"id": "claude-sonnet-4-5"},
            {"id": "claude-haiku-4-5"},
            {"id": "gpt-4o"},
            {},
        ]
    }
    with patch("backend.llm.service.httpx.get", return_value=response):
        assert list_provider_models("anthropic", "secret") == [
            "claude-haiku-4-5",
            "claude-sonnet-4-5",
        ]


@pytest.mark.parametrize("provider", ["openai", "ollama", "local"])
def test_non_anthropic_catalog_is_rejected(provider):
    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        list_provider_models(provider, "secret")
