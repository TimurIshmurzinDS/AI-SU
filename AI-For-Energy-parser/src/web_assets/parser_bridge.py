from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.ingestion.models import SourceAsset
from src.parsers.factory import build_default_registry


FORMAT_BY_SUFFIX = {
    ".xlsx": "excel",
    ".xls": "excel",
    ".csv": "csv",
    ".tsv": "csv",
    ".json": "json",
    ".xml": "xml",
    ".pdf": "pdf",
    ".html": "html",
    ".htm": "html",
    ".txt": "text",
    ".geojson": "geojson",
    ".zip": "zip",
    ".gpkg": "gis",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
}


def _enum_member_by_value_or_name(enum_cls, value: str):
    normalized = str(value).strip().casefold().replace("-", "_")

    for member in enum_cls:
        candidates = {
            str(member.value).casefold().replace("-", "_"),
            str(member.name).casefold().replace("-", "_"),
        }
        if normalized in candidates:
            return member

    return None


class ExistingParserBridge:
    def __init__(self):
        self._registry = None

    def _get_registry(self):
        if self._registry is None:
            self._registry = build_default_registry()
        return self._registry

    @staticmethod
    def _serialize(value: Any):
        if value is None:
            return None
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        if hasattr(value, "dict"):
            return value.dict()
        if isinstance(value, (dict, list, str, int, float, bool)):
            return value
        return {"repr": repr(value)}

    @staticmethod
    def _make_source_asset(
        *,
        path: Path,
        source_name: str | None,
        source_url: str | None,
        mime_type: str | None,
        sha256: str | None,
        size_bytes: int | None,
        asset_id: str | None,
    ) -> SourceAsset:
        from src.ingestion import models as ingestion_models

        AssetFormat = getattr(ingestion_models, "AssetFormat")
        SourceOrigin = getattr(ingestion_models, "SourceOrigin")

        suffix = path.suffix.lower()
        desired_format = FORMAT_BY_SUFFIX.get(suffix) or "unknown"

        detected_format = (
            _enum_member_by_value_or_name(AssetFormat, desired_format)
            or _enum_member_by_value_or_name(AssetFormat, suffix.lstrip("."))
            or _enum_member_by_value_or_name(AssetFormat, "unknown")
        )

        source_origin = (
            _enum_member_by_value_or_name(SourceOrigin, "web")
            or _enum_member_by_value_or_name(SourceOrigin, "url")
            or _enum_member_by_value_or_name(SourceOrigin, "remote")
        )

        if source_origin is None:
            source_origin = list(SourceOrigin)[0]

        kwargs = {
            "source_origin": source_origin,
            "original_filename": path.name,
            "input_path": str(path),
            "stored_path": str(path),
            "source_url": source_url,
            "source_name": source_name,
            "detected_format": detected_format,
            "detected_mime": mime_type,
            "format_confidence": 1.0,
            "sha256": sha256,
            "size_bytes": size_bytes,
            "metadata": {"ingestion_pipeline": "web_assets_v13_7_2"},
        }

        if asset_id:
            kwargs["asset_id"] = asset_id

        return SourceAsset(**kwargs)

    def parse(
        self,
        path: str | Path,
        *,
        source_name: str | None = None,
        source_url: str | None = None,
        mime_type: str | None = None,
        sha256: str | None = None,
        size_bytes: int | None = None,
        asset_id: str | None = None,
    ) -> dict:
        path = Path(path)
        registry = self._get_registry()

        source_asset = self._make_source_asset(
            path=path,
            source_name=source_name,
            source_url=source_url,
            mime_type=mime_type,
            sha256=sha256,
            size_bytes=size_bytes,
            asset_id=asset_id,
        )

        try:
            parser = registry.resolve(source_asset)
        except Exception as exc:
            return {
                "status": "PARSER_BRIDGE_UNAVAILABLE",
                "registry": "src.parsers.factory.build_default_registry",
                "parser": None,
                "error": str(exc),
                "detected_format": str(source_asset.detected_format.value),
                "result": None,
            }

        inspect_method = getattr(parser, "inspect", None)
        extract_method = getattr(parser, "extract", None)

        if not callable(extract_method):
            return {
                "status": "PARSER_BRIDGE_UNAVAILABLE",
                "registry": "src.parsers.factory.build_default_registry",
                "parser": type(parser).__name__,
                "error": "Resolved parser has no callable extract(asset, config) method",
                "result": None,
            }

        inspection = None
        if callable(inspect_method):
            try:
                inspection = inspect_method(source_asset)
            except Exception as exc:
                inspection = {"inspection_error": str(exc)}

        try:
            extracted = extract_method(source_asset, None)
        except TypeError:
            try:
                extracted = extract_method(source_asset)
            except Exception as exc:
                return {
                    "status": "PARSE_FAILED",
                    "registry": "src.parsers.factory.build_default_registry",
                    "parser": type(parser).__name__,
                    "error": str(exc),
                    "inspection": self._serialize(inspection),
                    "result": None,
                }
        except Exception as exc:
            return {
                "status": "PARSE_FAILED",
                "registry": "src.parsers.factory.build_default_registry",
                "parser": type(parser).__name__,
                "error": str(exc),
                "inspection": self._serialize(inspection),
                "result": None,
            }

        return {
            "status": "PARSED",
            "registry": "src.parsers.factory.build_default_registry",
            "parser": type(parser).__name__,
            "detected_format": str(source_asset.detected_format.value),
            "inspection": self._serialize(inspection),
            "result": self._serialize(extracted),
        }


class ExtractedArtifactStore:
    def __init__(self, root: str | Path = "storage/extracted/web_assets"):
        self.root = Path(root)

    def save(self, *, asset_id: str, parse_result: dict) -> Path:
        directory = self.root / asset_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "extracted.json"
        path.write_text(
            json.dumps(
                parse_result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        return path
