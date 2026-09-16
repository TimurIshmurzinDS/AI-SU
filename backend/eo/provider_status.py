"""Sanitized, short-lived live-probe state for /api/eo/status."""
from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from .diagnostics import SAFE_MESSAGES, STAGES

STATUS_PATH = Path(__file__).resolve().parents[1] / "data" / "processed" / "eo_provider_status.json"


def save_probe(*, stac_reachable: bool, asset_access_ready: bool, error: bool = False,
               stage: str | None = None, error_code: str | None = None) -> None:
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(json.dumps({
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "stac_reachable": bool(stac_reachable),
        "asset_access_ready": bool(asset_access_ready),
        "error": bool(error),
        "stage": stage if stage in STAGES else None,
        "error_code": error_code if error_code in SAFE_MESSAGES else None,
    }), encoding="utf-8")


def read_probe() -> dict:
    try:
        data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        checked = datetime.fromisoformat(data["checked_at"])
        if checked.tzinfo is None or datetime.now(timezone.utc) - checked > timedelta(hours=24):
            return {}
        return {
            "checked_at": checked.isoformat(),
            "stac_reachable": bool(data.get("stac_reachable")),
            "asset_access_ready": bool(data.get("asset_access_ready")),
            "error": bool(data.get("error")),
            "stage": data.get("stage") if data.get("stage") in STAGES else None,
            "error_code": data.get("error_code") if data.get("error_code") in SAFE_MESSAGES else None,
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def status_with_probe(base: dict) -> dict:
    status = dict(base)
    if not status.get("enabled"):
        return status
    probe = read_probe()
    status["stac_reachable"] = probe.get("stac_reachable", False)
    status["asset_access_ready"] = bool(
        status.get("credentials_configured") and probe.get("asset_access_ready")
    )
    status["asset_access_issue"] = bool(probe.get("stac_reachable") and probe.get("error"))
    status["last_probe"] = ({
        "checked_at": probe["checked_at"],
        "stage": probe.get("stage"),
        "error_code": probe.get("error_code") or (
            "UNCLASSIFIED_PREVIOUS_FAILURE" if probe.get("error") else None
        ),
    } if probe else None)
    if probe.get("error") and not probe.get("stac_reachable"):
        status["state"] = "ERROR"
    elif status["asset_access_ready"]:
        status["state"] = "ASSET_ACCESS_READY"
    elif status["stac_reachable"]:
        status["state"] = "STAC_REACHABLE"
    return status
