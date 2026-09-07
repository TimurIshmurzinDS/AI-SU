from unittest.mock import Mock, patch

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


def test_openai_catalog_excludes_non_text_models():
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "data": [
            {"id": "gpt-5"},
            {"id": "o3"},
            {"id": "gpt-4o-realtime-preview"},
            {"id": "text-embedding-3-large"},
            {"id": "dall-e-3"},
        ]
    }
    with patch("backend.llm.service.httpx.get", return_value=response):
        assert list_provider_models("openai", "secret") == ["gpt-5", "o3"]
