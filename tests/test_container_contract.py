from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dockerfile_is_pinned_multistage_and_non_root():
    content = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM node:22" in content
    assert "FROM postgres:16-bookworm AS postgres-tools" in content
    assert "FROM python:3.12" in content
    assert "AS frontend-builder" in content
    assert "AS ai-su-app" in content
    assert "npm ci" in content
    assert "USER ai-su" in content
    assert "EXPOSE 8000" in content
    assert "/api/health" in content
    assert "libexpat1 postgresql-client" in content
    assert "COPY backend/requirements.txt backend/requirements.txt" in content
    assert "COPY AI-For-Energy-parser/requirements.txt AI-For-Energy-parser/requirements.txt" in content
    assert "COPY AI-For-Energy-parser/requirements-forecast.txt AI-For-Energy-parser/requirements-forecast.txt" in content
    assert "--from=postgres-tools /usr/lib/postgresql/16/bin/pg_restore" in content
    assert "/var/lib/ai-su/forecast /var/lib/ai-su/parser /var/cache/ai-su" in content
    assert "mv /app/AI-For-Energy-parser/storage /app/parser-reference-data" in content
    assert "KZ_REFERENCE_HYDROGRAPHY_ROOT=/app/parser-reference-data/bronze/derived/hydro_kazakhstan" in content
    assert "KZ_BASIN_BOUNDARIES_PATH=/app/parser-reference-data/publications/kazakhstan_water/basin_boundaries.geojson" in content
    assert "KZ_ADMIN_BOUNDARIES_PATH=/app/parser-reference-data/publications/kazakhstan_water/administrative_boundaries.geojson" in content
    assert "ln -s /var/lib/ai-su/parser /app/AI-For-Energy-parser/storage" in content


def test_dockerfile_never_copies_private_runtime_roots():
    content = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    forbidden = ("COPY . .", "COPY .env", "COPY storage", "COPY secrets", "ADD .")
    assert not any(item in content for item in forbidden)
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for item in (".env", "storage", "secrets", "research/checkpoints", "release/staging"):
        assert item in ignored
    assert "**/.test-tmp" in ignored
    assert "**/storage" not in ignored
    assert "AI-For-Energy-parser/storage/**" in ignored
    assert "!AI-For-Energy-parser/storage/bronze/derived/hydro_kazakhstan/*_kazakhstan_subset.geojson" in ignored
    assert "!AI-For-Energy-parser/storage/bronze/derived/hydro_kazakhstan/*_kazakhstan_subset.json" in ignored


def test_entrypoint_has_signal_safe_explicit_modes():
    content = (ROOT / "scripts" / "container-entrypoint.sh").read_text(encoding="utf-8")
    for mode in ("serve", "migrate", "bootstrap", "compile"):
        assert f'"{mode}")' in content
    assert "exec " in content
    assert "uvicorn backend.api:app" in content
    assert "python -m scripts.container_bootstrap" in content
    assert "PYTHONPYCACHEPREFIX=/var/cache/ai-su/pyc" in content
    assert "compileall -q -f" in content


def test_core_and_optional_readiness_are_separate():
    content = (ROOT / "backend" / "api.py").read_text(encoding="utf-8")
    assert '"/api/ready"' in content
    assert '"/api/ready/full"' in content
    assert "deployment_readiness" in content
    assert "optional_service_readiness" in content


def test_backend_runtime_dependencies_are_explicit():
    content = (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    assert "pwdlib[argon2]" in content
    assert "email-validator" in content
    unified = (ROOT / "requirements-all.txt").read_text(encoding="utf-8")
    assert "huggingface-hub" in unified


def test_forecast_runtime_dependencies_are_installed_in_production_image():
    unified = (ROOT / "requirements-all.txt").read_text(encoding="utf-8")
    assert "-r AI-For-Energy-parser/requirements-forecast.txt" in unified
