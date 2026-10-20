"""Validated Kazakhstan country and regional boundary publication reader."""

from __future__ import annotations

import copy
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from .basin_boundaries import BoundaryPublicationError


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PUBLICATION = (
    PROJECT_ROOT
    / "AI-For-Energy-parser"
    / "storage"
    / "publications"
    / "kazakhstan_water"
    / "administrative_boundaries.geojson"
)


def publication_path() -> Path:
    configured = os.getenv("KZ_ADMIN_BOUNDARIES_PATH", "").strip()
    return Path(configured) if configured else DEFAULT_PUBLICATION


@lru_cache(maxsize=8)
def _read_publication(path_value: str, _mtime_ns: int, _size: int) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BoundaryPublicationError("Administrative boundary publication is unavailable") from exc
    if payload.get("type") != "FeatureCollection":
        raise BoundaryPublicationError("Administrative boundaries must be a FeatureCollection")
    metadata = dict(payload.get("metadata") or {})
    if metadata.get("review_status") not in {"VALIDATED", "SOURCE_PUBLISHED"}:
        raise BoundaryPublicationError("Administrative boundary publication is not publishable")
    if metadata.get("crs") != "EPSG:4326":
        raise BoundaryPublicationError("Administrative boundary publication must use EPSG:4326")
    if metadata.get("geometry_role") not in {
        "OFFICIAL_ADMINISTRATIVE_BOUNDARY",
        "CARTOGRAPHIC_ADMINISTRATIVE_BOUNDARY",
    }:
        raise BoundaryPublicationError("Administrative geometry role is invalid")
    required = ("source_asset_id", "source_checksum", "source_url", "source_version")
    if any(not str(metadata.get(key) or "").strip() for key in required):
        raise BoundaryPublicationError("Administrative boundary provenance is incomplete")

    features = list(payload.get("features") or [])
    country_count = 0
    region_ids: set[str] = set()
    for feature in features:
        properties = feature.get("properties") or {}
        level = str(properties.get("boundary_level") or "").strip().casefold()
        try:
            geometry = shape(feature.get("geometry"))
        except (TypeError, ValueError) as exc:
            raise BoundaryPublicationError("Administrative geometry is invalid") from exc
        if (
            geometry.geom_type not in {"Polygon", "MultiPolygon"}
            or geometry.is_empty
            or not geometry.is_valid
            or not (-180 <= geometry.bounds[0] <= geometry.bounds[2] <= 180)
            or not (-90 <= geometry.bounds[1] <= geometry.bounds[3] <= 90)
        ):
            raise BoundaryPublicationError("Administrative geometry is invalid")
        if level == "country":
            if properties.get("country_code") != "KZ":
                raise BoundaryPublicationError("Country boundary must use country_code KZ")
            country_count += 1
            feature["id"] = "KZ"
        elif level == "region":
            region_id = str(properties.get("region_id") or "").strip()
            if not region_id or region_id in region_ids:
                raise BoundaryPublicationError("Region IDs must be present and unique")
            region_ids.add(region_id)
            feature["id"] = region_id
        else:
            raise BoundaryPublicationError("Unknown administrative boundary level")
    if country_count != 1 or not region_ids:
        raise BoundaryPublicationError("Publication requires one country and current regions")
    return {"type": "FeatureCollection", "metadata": metadata, "features": features}


def _publication() -> dict[str, Any]:
    path = publication_path()
    try:
        stat = path.stat()
    except OSError as exc:
        raise BoundaryPublicationError("Administrative boundary publication is unavailable") from exc
    return copy.deepcopy(_read_publication(str(path.resolve()), stat.st_mtime_ns, stat.st_size))


def _subset(level: str) -> dict[str, Any]:
    payload = _publication()
    features = [
        feature
        for feature in payload["features"]
        if str((feature.get("properties") or {}).get("boundary_level") or "").casefold()
        == level
    ]
    return {
        "type": "FeatureCollection",
        "metadata": {**payload["metadata"], "boundary_level": level, "feature_count": len(features)},
        "features": features,
    }


def kazakhstan_boundary_feature_collection() -> dict[str, Any]:
    return _subset("country")


def region_boundaries_feature_collection() -> dict[str, Any]:
    return _subset("region")
