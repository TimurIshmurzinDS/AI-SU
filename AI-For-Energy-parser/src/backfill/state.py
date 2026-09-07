from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import time


STATE_VERSION = "V14.5D"
TERMINAL_CHECKPOINT_STATES = {"DONE", "SKIPPED"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_key_from_values(
    source: str,
    publication_date: str,
    url: str,
) -> str:
    payload = f"{source}|{publication_date}|{url}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class BackfillStateStore:
    """Backward-compatible V14.5D checkpoint state for historical backfill."""

    def __init__(self, path: str | Path = "storage/backfill/state.json"):
        self.path = Path(path)
        self._cache: dict | None = None

    @staticmethod
    def key_for(item: Any) -> str:
        return _stable_key_from_values(
            str(item.source),
            str(item.publication_date),
            str(item.url),
        )

    def load(self) -> dict:
        if self._cache is not None:
            return self._cache

        if not self.path.exists():
            self._cache = {"version": STATE_VERSION, "assets": {}}
            return self._cache

        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            # Do not overwrite an unreadable state file automatically.
            # The caller may still continue with an in-memory empty state.
            return {"version": STATE_VERSION, "assets": {}}

        if not isinstance(payload, dict):
            payload = {}

        assets = payload.get("assets")
        if not isinstance(assets, dict):
            assets = {}

        for row in assets.values():
            if not isinstance(row, dict):
                continue

            checkpoints = row.get("checkpoints")
            if not isinstance(checkpoints, dict):
                checkpoints = {}
                row["checkpoints"] = checkpoints

            legacy_status = str(row.get("status") or "").upper()
            if legacy_status in {
                "INGESTED",
                "PARSED",
                "OCR_DONE",
                "CANDIDATES_BUILT",
                "VALIDATED",
                "CANONICAL",
                "DWH_PROJECTED",
                "COMPLETE",
            }:
                checkpoints.setdefault(
                    "parsed",
                    {
                        "status": "DONE",
                        "updated_at": row.get("updated_at") or _now_iso(),
                        "metadata": {"migrated_from": legacy_status},
                    },
                )

            # Legacy rows can already contain later coarse statuses.
            legacy_stage_map = {
                "OCR_DONE": "ocr",
                "CANDIDATES_BUILT": "candidates",
                "VALIDATED": "validation",
                "CANONICAL": "canonical",
                "DWH_PROJECTED": "dwh",
                "COMPLETE": "complete",
            }
            stage = legacy_stage_map.get(legacy_status)
            if stage:
                checkpoints.setdefault(
                    stage,
                    {
                        "status": "DONE",
                        "updated_at": row.get("updated_at") or _now_iso(),
                        "metadata": {"migrated_from": legacy_status},
                    },
                )

        payload["version"] = STATE_VERSION
        payload["assets"] = assets
        self._cache = payload
        return self._cache

    def save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        state = dict(state)
        state["version"] = STATE_VERSION
        state.setdefault("assets", {})

        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        # V14.5E.5 WINDOWS ATOMIC REPLACE RETRY
        last_error: PermissionError | None = None
        for attempt in range(10):
            try:
                tmp.replace(self.path)
                last_error = None
                break
            except PermissionError as exc:
                last_error = exc
                time.sleep(0.1 * (attempt + 1))

        if last_error is not None:
            raise last_error
        self._cache = state

    def get_record(self, item: Any, *, state: dict | None = None) -> dict | None:
        state = state or self.load()
        return state.get("assets", {}).get(self.key_for(item))

    def ensure_record(self, item: Any, *, state: dict | None = None) -> tuple[dict, dict]:
        state = state or self.load()
        assets = state.setdefault("assets", {})
        key = self.key_for(item)
        row = assets.setdefault(
            key,
            {
                "source": str(item.source),
                "publication_date": str(item.publication_date),
                "url": str(item.url),
                "status": str(getattr(item, "status", "DISCOVERED")),
                "checkpoints": {},
                "updated_at": _now_iso(),
            },
        )
        row.setdefault("checkpoints", {})
        return state, row

    def checkpoint_status(self, item: Any, checkpoint: str) -> str | None:
        row = self.get_record(item)
        if not row:
            return None
        payload = row.get("checkpoints", {}).get(checkpoint)
        if not isinstance(payload, dict):
            return None
        status = payload.get("status")
        return str(status).upper() if status else None

    def checkpoint_done(self, item: Any, checkpoint: str) -> bool:
        return self.checkpoint_status(item, checkpoint) in TERMINAL_CHECKPOINT_STATES

    def mark(
        self,
        item: Any,
        checkpoint: str,
        status: str,
        *,
        error: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        status = str(status).upper()
        state, row = self.ensure_record(item)

        # Preserve lineage learned by the acquisition stage.
        for attr, field in [
            ("sha256", "sha256"),
            ("local_path", "local_path"),
            ("generic_asset_id", "generic_asset_id"),
        ]:
            value = getattr(item, attr, None)
            if value:
                row[field] = value

        row["checkpoints"][checkpoint] = {
            "status": status,
            "updated_at": _now_iso(),
            "error": error or "",
            "metadata": metadata or {},
        }
        row["updated_at"] = _now_iso()

        complete_payload = row.get("checkpoints", {}).get("complete")
        already_complete = (
            isinstance(complete_payload, dict)
            and str(complete_payload.get("status") or "").upper() == "DONE"
        )

        if checkpoint == "parsed" and status == "DONE" and not already_complete:
            row["status"] = "PARSED"
        elif checkpoint == "complete" and status == "DONE":
            row["status"] = "COMPLETE"
        elif status == "FAILED":
            row["status"] = f"{checkpoint.upper()}_FAILED"

        self.save(state)
