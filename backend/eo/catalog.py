"""Persistent, content-addressed EO catalog shared by local and remote inputs.

The filesystem copy is the operational registry and retry source.  Successful
measurements are additionally published to the analytical DWH by ``dwh.py``.
Large arrays never enter either catalog.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]
CATALOG_ROOT = ROOT / "backend" / "data" / "processed" / "eo"
_LOCK = threading.RLock()
CURRENT_QUALITY_STATUSES = {"USABLE"}
INVALID_SCIENTIFIC_STATUSES = {"INVALIDATED_PROCESSING_PROFILE"}


def observation_is_current(row: dict[str, Any]) -> bool:
    """Processing usability is distinct from independent scientific validation."""
    return (
        row.get("quality_status") in CURRENT_QUALITY_STATUSES
        and row.get("scientific_validation_status") not in INVALID_SCIENTIFIC_STATUSES
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_id(prefix: str, *parts: Any, length: int = 24) -> str:
    raw = "|".join(json.dumps(part, sort_keys=True, default=str) for part in parts)
    return f"{prefix}-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:length]


def parameters_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _safe_name(identifier: str) -> str:
    if not identifier or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in identifier):
        raise ValueError("INVALID_CATALOG_IDENTIFIER")
    return identifier


class EOCatalog:
    def __init__(self, root: Path = CATALOG_ROOT):
        self.root = root
        for folder in ("previews", "scenes", "runs", "observations"):
            (root / folder).mkdir(parents=True, exist_ok=True)

    def _path(self, group: str, identifier: str) -> Path:
        return self.root / group / f"{_safe_name(identifier)}.json"

    def put(self, group: str, identifier: str, payload: dict[str, Any]) -> dict[str, Any]:
        path = self._path(group, identifier)
        body = {**payload, f"{group[:-1]}_id": payload.get(f"{group[:-1]}_id", identifier)}
        encoded = json.dumps(body, ensure_ascii=False, indent=2, default=str)
        with _LOCK:
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(encoded, encoding="utf-8")
            tmp.replace(path)
        return body

    def get(self, group: str, identifier: str) -> dict[str, Any] | None:
        path = self._path(group, identifier)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list(self, group: str, *, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        paths = sorted((self.root / group).glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        result: list[dict[str, Any]] = []
        for path in paths[offset:offset + limit]:
            try:
                result.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return result

    def save_preview(self, payload: dict[str, Any]) -> dict[str, Any]:
        preview_id = payload.get("preview_id") or stable_id("eo-preview", payload)
        return self.put("previews", preview_id, {**payload, "preview_id": preview_id})

    def save_scene(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.put("scenes", payload["scene_id"], payload)

    def save_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.put("runs", payload["processing_run_id"], payload)

    def save_observations(self, rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        saved = []
        for row in rows:
            saved.append(self.put("observations", row["observation_id"], row))
        return saved

    def observations(self, *, entity_id: str | None = None, metric: str | None = None,
                     quality: str | None = None, start: str | None = None,
                     end: str | None = None, include_history: bool = False,
                     limit: int = 100, offset: int = 0) -> tuple[list[dict], int]:
        rows = self.list("observations", limit=5000)
        def include(row: dict[str, Any]) -> bool:
            acquired = str(row.get("acquisition_datetime") or "")
            return not (
                (not include_history and not observation_is_current(row))
                or (entity_id and row.get("canonical_entity_id") != entity_id)
                or (metric and row.get("metric") != metric)
                or (quality and row.get("quality_status") != quality)
                or (start and acquired < start)
                or (end and acquired > end + "T23:59:59")
            )
        filtered = [row for row in rows if include(row)]
        filtered.sort(key=lambda row: (str(row.get("acquisition_datetime") or ""), row.get("metric", "")), reverse=True)
        return filtered[offset:offset + max(1, min(limit, 500))], len(filtered)


catalog = EOCatalog()
