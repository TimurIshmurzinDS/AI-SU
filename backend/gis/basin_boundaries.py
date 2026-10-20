"""Validated eight-basin publication reader for public GIS endpoints."""

from __future__ import annotations

import copy
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from shapely.geometry import box, shape


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PUBLICATION = (
    PROJECT_ROOT
    / "AI-For-Energy-parser"
    / "storage"
    / "publications"
    / "kazakhstan_water"
    / "basin_boundaries.geojson"
)
KAZAKHSTAN_EXTENT = box(46.0, 40.0, 88.0, 56.0)
BASIN_IDS = frozenset({
    "ARAL_SYRDARYA",
    "BALKHASH_ALAKOL",
    "IRTYSH",
    "ISHIM",
    "NURA_SARYSU",
    "TOBOL_TORGAI",
    "ZHAYIK_CASPIAN",
    "SHU_TALAS",
})


class BoundaryPublicationError(ValueError):
    pass


def publication_path() -> Path:
    configured = os.getenv("KZ_BASIN_BOUNDARIES_PATH", "").strip()
    return Path(configured) if configured else DEFAULT_PUBLICATION


def _validated_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    metadata = dict(payload.get("metadata") or {})
    required = (
        "source_asset_id",
        "source_checksum",
        "source_url",
        "source_version",
        "derivation_method",
        "review_status",
        "crs",
    )
    missing = [key for key in required if not str(metadata.get(key) or "").strip()]
    if missing:
        raise BoundaryPublicationError(
            f"Basin publication metadata is incomplete: {', '.join(missing)}"
        )
    if (
        metadata["derivation_method"] == "OFFICIAL_TEXT_DERIVED_GEOMETRY"
        and metadata["review_status"] != "VALIDATED"
    ):
        raise BoundaryPublicationError("Basin publication must be VALIDATED")
    official_text = (
        metadata["review_status"] == "VALIDATED"
        and metadata["derivation_method"] == "OFFICIAL_TEXT_DERIVED_GEOMETRY"
    )
    source_geometry = (
        metadata["review_status"] == "SOURCE_PUBLISHED"
        and metadata["derivation_method"] == "SOURCE_GEOJSON_NORMALIZATION"
        and metadata.get("coverage") == "ALL_EIGHT_KAZAKHSTAN_WATER_BASINS"
        and str(metadata.get("publisher") or "").strip()
    )
    if not official_text and not source_geometry:
        raise BoundaryPublicationError("Basin publication validation status is unsupported")
    if metadata["crs"] != "EPSG:4326":
        raise BoundaryPublicationError("Basin publication must use EPSG:4326")
    reviewers = {
        str(value).strip() for value in metadata.get("reviewers", []) if str(value).strip()
    }
    if official_text and len(reviewers) < 2:
        raise BoundaryPublicationError("Basin publication requires two reviewers")
    return metadata


@lru_cache(maxsize=8)
def _read_publication(path_value: str, _mtime_ns: int, _size: int) -> dict[str, Any]:
    path = Path(path_value)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BoundaryPublicationError("Basin boundary publication is unavailable") from exc
    if payload.get("type") != "FeatureCollection":
        raise BoundaryPublicationError("Basin publication must be a FeatureCollection")
    metadata = _validated_metadata(payload)
    features = list(payload.get("features") or [])
    basin_ids = [
        str((feature.get("properties") or {}).get("basin_id") or "").strip().upper()
        for feature in features
    ]
    if len(features) != 8 or set(basin_ids) != BASIN_IDS or len(set(basin_ids)) != 8:
        raise BoundaryPublicationError("Basin publication must contain the eight stable basin IDs")
    for feature, basin_id in zip(features, basin_ids, strict=True):
        properties = feature.get("properties") or {}
        if not properties.get("aliases") or not properties.get("source_locator"):
            raise BoundaryPublicationError(f"Basin {basin_id} has incomplete source identity")
        try:
            geometry = shape(feature.get("geometry"))
        except (TypeError, ValueError) as exc:
            raise BoundaryPublicationError(f"Basin {basin_id} geometry is invalid") from exc
        if (
            geometry.geom_type not in {"Polygon", "MultiPolygon"}
            or geometry.is_empty
            or not geometry.is_valid
            or not geometry.intersects(KAZAKHSTAN_EXTENT)
            or not all(
                math_bound
                for math_bound in (
                    -180 <= geometry.bounds[0] <= 180,
                    -90 <= geometry.bounds[1] <= 90,
                    -180 <= geometry.bounds[2] <= 180,
                    -90 <= geometry.bounds[3] <= 90,
                )
            )
        ):
            raise BoundaryPublicationError(f"Basin {basin_id} geometry is invalid")
        feature["id"] = basin_id
        properties["basin_id"] = basin_id
        feature["properties"] = properties
    return {
        "type": "FeatureCollection",
        "metadata": {**metadata, "feature_count": len(features)},
        "features": features,
    }


def basin_boundaries_feature_collection() -> dict[str, Any]:
    path = publication_path()
    try:
        stat = path.stat()
    except OSError as exc:
        raise BoundaryPublicationError("Basin boundary publication is unavailable") from exc
    return copy.deepcopy(_read_publication(str(path.resolve()), stat.st_mtime_ns, stat.st_size))
