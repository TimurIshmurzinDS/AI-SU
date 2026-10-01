from types import SimpleNamespace

from backend.agent_hub import digest
from backend.agent_hub.providers import AnthropicDigestProvider


def test_anthropic_digest_provider_uses_project_model(monkeypatch):
    captured = {}

    class Messages:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="# Digest")]
            )

    class Client:
        def __init__(self, api_key):
            captured["api_key"] = api_key
            self.messages = Messages()

    fake_sdk = SimpleNamespace(Anthropic=Client, __version__="test")
    monkeypatch.setitem(__import__("sys").modules, "anthropic", fake_sdk)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_MODEL", "claude-test")

    provider = AnthropicDigestProvider()
    result = provider.generate(payload={"metric": 1})

    assert result == "# Digest"
    assert captured["api_key"] == "test-key"
    assert captured["model"] == "claude-test"
    assert captured["messages"][0]["role"] == "user"


def test_digest_falls_back_without_local_model(monkeypatch):
    monkeypatch.setattr(digest, "platform_snapshot", lambda: {"dwh": {}, "graph": {}})
    monkeypatch.setattr(digest, "observation_stats", lambda: {})
    monkeypatch.setattr(digest, "source_coverage", lambda: {})
    monkeypatch.setattr(
        digest,
        "AnthropicDigestProvider",
        lambda: (_ for _ in ()).throw(RuntimeError("Claude unavailable")),
    )
    monkeypatch.setattr(digest, "insert_report", lambda **kwargs: kwargs)

    report = digest.create_data_digest_report()

    assert report["status"] == "completed_with_fallback"
    assert report["provider"] == "deterministic-fallback"
    assert report["metrics"]["anthropic_error"] == "Claude unavailable"
    assert "локальной модели" not in report["content_markdown"]
