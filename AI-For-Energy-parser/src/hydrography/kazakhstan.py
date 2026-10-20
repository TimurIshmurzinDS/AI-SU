"""Validated national hydrography helpers for Kazakhstan publications."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from src.scope.hydro_scope import BASIN_IDS


OFFICIAL_BOUNDARY_METHOD = "OFFICIAL_TEXT_DERIVED_GEOMETRY"


@dataclass(frozen=True)
class BoundaryPublication:
    features: tuple[dict[str, Any], ...]
    source_asset_id: str
    source_checksum: str
    source_url: str
    source_version: str
    derivation_method: str
    review_status: str
    reviewers: tuple[str, ...]

    def feature_collection(self) -> dict[str, Any]:
        return {
            "type": "FeatureCollection",
            "metadata": {
                "source_asset_id": self.source_asset_id,
                "source_checksum": self.source_checksum,
                "source_url": self.source_url,
                "source_version": self.source_version,
                "derivation_method": self.derivation_method,
                "review_status": self.review_status,
                "reviewers": list(self.reviewers),
            },
            "features": list(self.features),
        }


def parse_official_basin_boundaries(asset) -> BoundaryPublication:
    """Validate a reviewed GeoJSON derivation of MWRI Order No. 1-OD."""

    path = Path(str(getattr(asset, "stored_path", "") or ""))
    if not path.is_file():
        raise FileNotFoundError(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("type") != "FeatureCollection":
        raise ValueError("Official basin publication must be a FeatureCollection")

    metadata = payload.get("metadata") or {}
    reviewers = tuple(str(value).strip() for value in metadata.get("reviewers", []) if str(value).strip())
    if len(set(reviewers)) < 2:
        raise ValueError("Official boundary derivation requires two independent reviewers")
    if metadata.get("review_status") != "VALIDATED":
        raise ValueError("Official boundary derivation is not VALIDATED")
    if metadata.get("derivation_method") != OFFICIAL_BOUNDARY_METHOD:
        raise ValueError("Official boundary derivation method is not declared")

    features = tuple(payload.get("features") or ())
    basin_ids = [str((feature.get("properties") or {}).get("basin_id") or "") for feature in features]
    if len(features) != len(BASIN_IDS) or set(basin_ids) != set(BASIN_IDS):
        raise ValueError("Official boundary publication must contain all eight basin IDs exactly once")
    if len(basin_ids) != len(set(basin_ids)):
        raise ValueError("Official boundary publication contains duplicate basin IDs")

    for feature in features:
        properties = feature.get("properties") or {}
        geometry = shape(feature.get("geometry"))
        if geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError(f"Basin {properties.get('basin_id')} is not polygonal")
        if geometry.is_empty or not geometry.is_valid:
            raise ValueError(f"Basin {properties.get('basin_id')} geometry is invalid")
        if not properties.get("source_locator"):
            raise ValueError(f"Basin {properties.get('basin_id')} has no source locator")
        if not properties.get("aliases"):
            raise ValueError(f"Basin {properties.get('basin_id')} has no aliases")

    return BoundaryPublication(
        features=features,
        source_asset_id=str(getattr(asset, "asset_id")),
        source_checksum=str(getattr(asset, "sha256")),
        source_url=str(getattr(asset, "source_url")),
        source_version=str(metadata.get("source_version") or ""),
        derivation_method=OFFICIAL_BOUNDARY_METHOD,
        review_status="VALIDATED",
        reviewers=reviewers,
    )


def _overlap_measure(geometry: BaseGeometry, intersection: BaseGeometry) -> tuple[float, float]:
    if geometry.geom_type in {"LineString", "MultiLineString"}:
        return geometry.length, intersection.length
    if geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return geometry.area, intersection.area
    return 1.0, 1.0 if not intersection.is_empty else 0.0


def assign_basin_membership(
    geometry: BaseGeometry,
    basins: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Rank every intersected basin without converting overlap into identity."""

    if geometry.is_empty or not geometry.is_valid:
        raise ValueError("Hydro feature geometry must be non-empty and valid")
    matches: list[dict[str, Any]] = []
    for feature in basins:
        basin_id = str((feature.get("properties") or {}).get("basin_id") or "")
        if basin_id not in BASIN_IDS:
            continue
        basin = shape(feature.get("geometry"))
        intersection = geometry.intersection(basin)
        denominator, overlap = _overlap_measure(geometry, intersection)
        if overlap <= 0 or denominator <= 0:
            continue
        matches.append({
            "basin_id": basin_id,
            "overlap_ratio": overlap / denominator,
            "spatial_predicate": "intersects",
            "ambiguous": False,
        })
    matches.sort(key=lambda item: (-item["overlap_ratio"], item["basin_id"]))
    ambiguous = len(matches) > 1
    return [{**item, "ambiguous": ambiguous} for item in matches]


def build_reach_adjacency(features: Iterable[dict[str, Any]]) -> list[dict[str, str]]:
    """Build only source-ID-backed HydroRIVERS downstream edges."""

    indexed: dict[str, dict[str, Any]] = {}
    for feature in features:
        properties = feature.get("properties") or {}
        source_id = str(properties.get("HYRIV_ID") or "").strip()
        if not source_id:
            continue
        if source_id in indexed:
            raise ValueError(f"Duplicate HydroRIVERS source ID: {source_id}")
        indexed[source_id] = feature

    edges = []
    for source_id, feature in indexed.items():
        downstream_id = str((feature.get("properties") or {}).get("NEXT_DOWN") or "").strip()
        if downstream_id in {"", "0", "-1"} or downstream_id not in indexed:
            continue
        edges.append({
            "upstream_source_feature_id": source_id,
            "downstream_source_feature_id": downstream_id,
            "relation": "FLOWS_INTO",
            "evidence_type": "DIRECT",
            "evidence_method": "SOURCE_NEXT_DOWN_ID",
        })
    return sorted(
        edges,
        key=lambda edge: (
            edge["upstream_source_feature_id"],
            edge["downstream_source_feature_id"],
        ),
    )
