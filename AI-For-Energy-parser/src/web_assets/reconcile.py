from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DATA_EXTENSIONS = {
    ".pdf", ".csv", ".tsv", ".xlsx", ".xls",
    ".json", ".xml", ".geojson", ".zip", ".gpkg", ".txt",
}

IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".avif",
}

NOISE_PATH_TOKENS = (
    "/favicon/", "/favicons/", "/themes/", "/theme/",
    "/icons/", "/logo", "/logos/", "/profile/", "/profiles/",
    "/styles/", "/style/", "/css/", "/js/",
)

NOISE_FILENAMES = {"manifest.json", "site.webmanifest"}


def classify_asset(payload: dict) -> tuple[str, str]:
    child_url = str(payload.get("child_url") or "")
    filename = str(payload.get("filename") or "")
    url_lower = child_url.casefold()

    extension = (
        str(payload.get("extension") or "").lower()
        or Path(urlparse(child_url).path).suffix.lower()
        or Path(filename).suffix.lower()
    )

    if extension in IMAGE_EXTENSIONS:
        return "IGNORED_NOISE", "IMAGE_OR_STATIC_EXTENSION"

    url_filename = Path(urlparse(child_url).path).name.casefold()
    if filename.casefold() in NOISE_FILENAMES or url_filename in NOISE_FILENAMES:
        return "IGNORED_NOISE", "SITE_MANIFEST"

    if any(token in url_lower for token in NOISE_PATH_TOKENS):
        return "IGNORED_NOISE", "STATIC_SITE_PATH"

    if ",https:/" in url_lower or ",http:/" in url_lower:
        return "IGNORED_NOISE", "MALFORMED_CONCATENATED_URL"

    mime_type = str(payload.get("mime_type") or "").casefold()
    if mime_type.startswith("image/"):
        return "IGNORED_NOISE", "IMAGE_MIME_TYPE"

    if extension in DATA_EXTENSIONS:
        return "KEEP", "DATA_DOCUMENT_EXTENSION"

    if not extension and ("text/html" in mime_type or payload.get("parser_name") is None):
        return "IGNORED_NOISE", "LEGACY_NAVIGATION_OR_EXTENSIONLESS_ASSET"

    return "KEEP", "NON_IMAGE_EXISTING_ASSET"


class WebAssetStateReconciler:
    def __init__(self, state_path: str | Path = "storage/web_assets/state.json"):
        self.state_path = Path(state_path)

    def load(self) -> dict:
        if not self.state_path.exists():
            return {"by_url": {}, "by_sha256": {}, "assets": {}, "lineage": {}}
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def reconcile(self, *, apply: bool) -> dict:
        original = self.load()
        state = copy.deepcopy(original)

        assets = state.get("assets", {})
        by_url = state.get("by_url", {})

        kept = 0
        ignored = 0
        reasons = {}
        ignored_asset_ids = set()
        now = datetime.now(timezone.utc).isoformat()

        for asset_id, payload in assets.items():
            action, reason = classify_asset(payload)
            reasons[reason] = reasons.get(reason, 0) + 1

            if action == "KEEP":
                kept += 1
                continue

            ignored += 1
            ignored_asset_ids.add(asset_id)

            metadata = dict(payload.get("metadata") or {})
            metadata.update({
                "v13_7_3_reconciled": True,
                "ignore_reason": reason,
                "ignored_at": now,
                "bronze_preserved": True,
            })
            payload["metadata"] = metadata
            payload["status"] = "IGNORED_NOISE"

        new_by_url = {
            url: asset_id
            for url, asset_id in by_url.items()
            if asset_id not in ignored_asset_ids
        }
        state["by_url"] = new_by_url

        result = {
            "mode": "APPLY" if apply else "DRY_RUN",
            "assets_total": len(assets),
            "kept": kept,
            "ignored_noise": ignored,
            "active_urls_before": len(by_url),
            "active_urls_after": len(new_by_url),
            "active_urls_removed": len(by_url) - len(new_by_url),
            "bronze_deleted": False,
            "canonical_written": False,
            "dwh_written": False,
            "graphdb_written": False,
            "state_written": False,
            "reasons": reasons,
        }

        if apply:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            if self.state_path.exists():
                backup = self.state_path.parent / (
                    "state_before_v13_7_3_"
                    + datetime.now().strftime("%Y%m%d_%H%M%S")
                    + ".json"
                )
                backup.write_text(
                    self.state_path.read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                result["backup_path"] = str(backup)

            temp = self.state_path.with_suffix(".json.tmp")
            temp.write_text(
                json.dumps(state, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            temp.replace(self.state_path)
            result["state_written"] = True

        return result
