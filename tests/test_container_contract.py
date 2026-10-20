from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dockerfile_is_pinned_multistage_and_non_root():
    content = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM node:22" in content
    assert "FROM python:3.12" in content
    assert "AS frontend-builder" in content
    assert "AS ai-su-app" in content
    assert "npm ci" in content
    assert "USER ai-su" in content
    assert "EXPOSE 8000" in content
    assert "/api/health" in content


def test_dockerfile_never_copies_private_runtime_roots():
    content = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    forbidden = ("COPY . .", "COPY .env", "COPY storage", "COPY secrets", "ADD .")
    assert not any(item in content for item in forbidden)
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for item in (".env", "storage", "secrets", "research/checkpoints", "release/staging"):
        assert item in ignored


def test_entrypoint_has_signal_safe_explicit_modes():
    content = (ROOT / "scripts" / "container-entrypoint.sh").read_text(encoding="utf-8")
    for mode in ("serve", "migrate", "bootstrap", "compile"):
        assert f'"{mode}")' in content
    assert "exec " in content
    assert "uvicorn backend.api:app" in content


def test_core_and_optional_readiness_are_separate():
    content = (ROOT / "backend" / "api.py").read_text(encoding="utf-8")
    assert '"/api/ready"' in content
    assert '"/api/ready/full"' in content
    assert "deployment_readiness" in content
    assert "optional_service_readiness" in content
