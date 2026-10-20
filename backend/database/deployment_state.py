"""Persistent, non-secret deployment state shared by bootstrap and readiness."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Callable


SCHEMA_VERSION = "2026.10-kazakhstan-water-v1"
STATE_FILE_NAME = "deployment-state.json"
REQUIRED_ARTIFACT_DIRS = ("artifacts", "forecast")


def data_root(value: str | Path | None = None) -> Path:
    return Path(value or os.getenv("AI_SU_DATA_ROOT", "/var/lib/ai-su")).resolve()


def state_path(root: str | Path | None = None) -> Path:
    return data_root(root) / STATE_FILE_NAME


def read_deployment_state(root: str | Path | None = None) -> dict[str, Any]:
    path = state_path(root)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def write_deployment_state(root: str | Path, state: dict[str, Any]) -> Path:
    """Atomically replace the state record; never expose environment values."""

    target = state_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{STATE_FILE_NAME}.", dir=target.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def ensure_artifact_directories(root: str | Path | None = None) -> tuple[Path, ...]:
    base = data_root(root)
    paths = tuple(base / name for name in REQUIRED_ARTIFACT_DIRS)
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)
    return paths


def deployment_readiness(root: str | Path | None = None) -> dict[str, bool]:
    base = data_root(root)
    state = read_deployment_state(base)
    migrations_ready = (
        state.get("status") == "ready"
        and state.get("schema_version") == SCHEMA_VERSION
    )
    artifact_ready = all(
        path.is_dir() and os.access(path, os.R_OK | os.W_OK)
        for path in (base / name for name in REQUIRED_ARTIFACT_DIRS)
    )
    return {"migrations": migrations_ready, "artifact_store": artifact_ready}


def optional_service_readiness(probe: Callable[[str], bool]) -> dict[str, bool]:
    """Probe full-profile dependencies without returning internal addresses."""

    graphdb = os.getenv("GRAPHDB_URL", "http://graphdb:7200").rstrip("/")
    qgis = os.getenv("QGIS_WMS_INTERNAL_URL", "http://qgis-nginx/qgis-server/")
    targets = {"graphdb": f"{graphdb}/rest/repositories", "qgis": qgis}
    checks: dict[str, bool] = {}
    for name, target in targets.items():
        try:
            checks[name] = bool(probe(target))
        except Exception:
            checks[name] = False
    return checks
