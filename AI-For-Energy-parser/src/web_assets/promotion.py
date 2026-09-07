from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

from src.core.enums import SourceOrigin
from src.facts.service import CandidateFactService
from src.ingestion.service import IngestionService
from src.validation.service import ValidationService


STRICT_EXTENSIONS = {
    ".pdf", ".csv", ".tsv", ".xlsx", ".xls",
    ".json", ".xml", ".geojson", ".zip", ".gpkg", ".txt",
}


def _dump(value: Any):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, tuple):
        return [_dump(item) for item in value]
    if isinstance(value, list):
        return [_dump(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _dump(v) for k, v in value.items()}
    return value


class WebAssetPromotionService:
    """
    Promote already downloaded/parsed web child assets into the normal
    ingestion -> ExtractedDocument -> Evidence -> Candidate -> Validation
    -> Canonical staging path.

    This layer intentionally does NOT write PostgreSQL or GraphDB.
    """

    def __init__(
        self,
        *,
        state_path: str | Path = "storage/web_assets/state.json",
        promotion_state_path: str | Path = (
            "storage/web_assets/downstream_state.json"
        ),
        bronze_root: str | Path = "storage/bronze/web_assets",
    ):
        self.state_path = Path(state_path)
        self.promotion_state_path = Path(promotion_state_path)
        self.bronze_root = Path(bronze_root)

    @staticmethod
    def _load_json(path: Path, default):
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def _load_web_state(self) -> dict:
        return self._load_json(self.state_path, {})

    def _load_promotion_state(self) -> dict:
        data = self._load_json(
            self.promotion_state_path,
            {"version": "13.9A", "processed": {}},
        )
        data.setdefault("version", "13.9A")
        data.setdefault("processed", {})
        return data

    @staticmethod
    def _iter_assets(state: dict):
        assets = state.get("assets", {})
        if isinstance(assets, dict):
            return list(assets.values())
        if isinstance(assets, list):
            return assets
        return []

    @staticmethod
    def _asset_key(item: dict) -> str:
        asset_id = str(
            item.get("asset_id")
            or item.get("web_asset_id")
            or ""
        ).strip()
        sha = str(
            item.get("sha256")
            or item.get("content_sha256")
            or item.get("sha")
            or ""
        ).strip().lower()
        return f"{asset_id}:{sha}"

    @staticmethod
    def _source_name(item: dict) -> str:
        return str(
            item.get("source_name")
            or item.get("source")
            or "web"
        )

    @staticmethod
    def _source_url(item: dict) -> str | None:
        for key in (
            "final_url",
            "child_url",
            "url",
            "source_url",
        ):
            value = item.get(key)
            if value:
                return str(value)
        return None

    @staticmethod
    def _sha(item: dict) -> str:
        return str(
            item.get("sha256")
            or item.get("content_sha256")
            or item.get("sha")
            or ""
        ).strip().lower()

    @staticmethod
    def _status(item: dict) -> str:
        return str(item.get("status") or "").upper()

    def _resolve_local_path(self, item: dict) -> Path | None:
        for key in (
            "bronze_path",
            "local_path",
            "stored_path",
            "path",
        ):
            value = item.get(key)
            if not value:
                continue
            path = Path(str(value))
            if path.exists() and path.is_file():
                return path

        sha = self._sha(item)
        if len(sha) >= 8:
            directory = self.bronze_root / sha[:2] / sha
            if directory.exists():
                candidates = [
                    p
                    for p in directory.iterdir()
                    if p.is_file()
                    and p.suffix.lower() in STRICT_EXTENSIONS
                ]
                if len(candidates) == 1:
                    return candidates[0]
                if candidates:
                    return sorted(candidates)[0]

        return None

    @staticmethod
    def _canonical_service():
        module = importlib.import_module(
            "src.canonical.service"
        )

        direct = getattr(
            module,
            "CanonicalService",
            None,
        )
        if direct is not None:
            return direct()

        # Compatibility fallback: pick a no-arg service exposing build_asset.
        for name in dir(module):
            obj = getattr(module, name)
            if not isinstance(obj, type):
                continue
            if not name.lower().endswith("service"):
                continue
            if not hasattr(obj, "build_asset"):
                continue
            try:
                return obj()
            except TypeError:
                continue

        raise RuntimeError(
            "No canonical service with build_asset(asset_id) "
            "was found in src.canonical.service"
        )

    def plan(
        self,
        *,
        source_name: str | None = None,
    ) -> list[dict]:
        state = self._load_web_state()
        promotion_state = self._load_promotion_state()
        processed = promotion_state["processed"]

        rows = []

        for item in self._iter_assets(state):
            if not isinstance(item, dict):
                continue

            source = self._source_name(item)

            if source_name and source != source_name:
                continue

            status = self._status(item)
            if status not in {
                "PARSED",
                "REUSED_URL",
                "REUSED_CONTENT",
            }:
                continue

            key = self._asset_key(item)
            local_path = self._resolve_local_path(item)
            prior = processed.get(key)

            if prior and prior.get("status") == "PROMOTED":
                plan_status = "ALREADY_PROMOTED"
            elif local_path is None:
                plan_status = "MISSING_LOCAL_FILE"
            else:
                plan_status = "READY"

            rows.append(
                {
                    "web_asset_id": (
                        item.get("asset_id")
                        or item.get("web_asset_id")
                    ),
                    "source_name": source,
                    "source_url": self._source_url(item),
                    "sha256": self._sha(item),
                    "web_status": status,
                    "local_path": (
                        str(local_path)
                        if local_path
                        else None
                    ),
                    "promotion_key": key,
                    "status": plan_status,
                    "generic_asset_id": (
                        prior.get("generic_asset_id")
                        if prior
                        else None
                    ),
                }
            )

        return rows

    def promote(
        self,
        *,
        apply: bool = False,
        source_name: str | None = None,
    ) -> dict:
        rows = self.plan(source_name=source_name)

        summary = {
            "mode": "APPLY" if apply else "DRY_RUN",
            "total": len(rows),
            "ready": 0,
            "already_promoted": 0,
            "missing_local_file": 0,
            "promoted": 0,
            "failed": 0,
            "candidate_built": 0,
            "validated": 0,
            "canonical_staged": 0,
            "dwh_written": False,
            "graphdb_written": False,
            "rows": [],
        }

        promotion_state = self._load_promotion_state()

        for row in rows:
            status = row["status"]

            if status == "ALREADY_PROMOTED":
                summary["already_promoted"] += 1
                summary["rows"].append(row)
                continue

            if status == "MISSING_LOCAL_FILE":
                summary["missing_local_file"] += 1
                summary["rows"].append(row)
                continue

            summary["ready"] += 1

            if not apply:
                summary["rows"].append(row)
                continue

            try:
                ingestion = IngestionService()

                asset = ingestion.ingest_local_file(
                    row["local_path"],
                    source_origin=SourceOrigin.AUTO_DOWNLOAD,
                    source_name=row["source_name"],
                    source_url=row["source_url"],
                    extra_metadata={
                        "web_asset_id":
                            row["web_asset_id"],
                        "web_asset_sha256":
                            row["sha256"],
                        "web_asset_promotion":
                            "V13.9A.1",
                    },
                )

                (
                    document,
                    inspection,
                    extracted_path,
                ) = ingestion.parse_asset(asset)

                generic_asset_id = asset.asset_id
                row["generic_asset_id"] = generic_asset_id

                fact_result = (
                    CandidateFactService()
                    .build_asset(generic_asset_id)
                )
                summary["candidate_built"] += 1

                validation_result = (
                    ValidationService()
                    .validate_asset(generic_asset_id)
                )
                summary["validated"] += 1

                canonical_result = (
                    self._canonical_service()
                    .build_asset(generic_asset_id)
                )
                summary["canonical_staged"] += 1

                promotion_state["processed"][
                    row["promotion_key"]
                ] = {
                    "status": "PROMOTED",
                    "generic_asset_id": generic_asset_id,
                    "source_name": row["source_name"],
                    "source_url": row["source_url"],
                    "sha256": row["sha256"],
                    "fact_result": _dump(fact_result),
                    "validation_result":
                        _dump(validation_result),
                    "canonical_result":
                        _dump(canonical_result),
                }

                row["status"] = "PROMOTED"
                summary["promoted"] += 1

            except Exception as exc:
                row["status"] = "FAILED"
                row["error"] = (
                    f"{type(exc).__name__}: {exc}"
                )
                summary["failed"] += 1

            summary["rows"].append(row)

        if apply:
            self.promotion_state_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            self.promotion_state_path.write_text(
                json.dumps(
                    promotion_state,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )

        return summary
