"""Analyst-facing, read-only projection of persisted satellite products."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from backend.analytics.service import engine


KAZAKHSTAN_BBOX = (46.0, 40.0, 88.0, 56.0)

_SATELLITE_PRODUCTS_FALLBACK_SQL = """
SELECT
    artifact.derived_artifact_id,
    artifact.artifact_type,
    artifact.storage_uri AS artifact_storage_uri,
    artifact.checksum_sha256 AS artifact_checksum_sha256,
    artifact.provenance AS artifact_provenance,
    run.processing_run_id,
    run.method_version,
    run.parameters_hash,
    run.quality_status,
    run.blocker_code,
    run.provenance AS run_provenance,
    run.canonical_entity_id,
    entity.entity_id,
    entity.canonical_name,
    entity.status AS entity_status,
    run.aoi_spatial_id,
    run.aoi_checksum,
    scene.scene_id,
    scene.provider,
    scene.collection,
    scene.acquisition_datetime,
    scene.spatial_extent,
    scene.cloud_cover_scene_percent,
    scene.source_asset_id,
    scene.source_url,
    observation.observation_id,
    observation.metric,
    observation.value,
    observation.unit,
    observation.measurement_scope,
    observation.scene_coverage_fraction,
    observation.valid_coverage_fraction,
    observation.scientific_validation_status,
    observation.definition,
    observation.denominator
FROM eo_derived_artifact artifact
JOIN eo_processing_run run
  ON run.processing_run_id = artifact.processing_run_id
JOIN eo_scene scene ON scene.scene_id = run.scene_id
LEFT JOIN fact_eo_observation observation
  ON observation.derived_artifact_id = artifact.derived_artifact_id
 AND observation.processing_run_id = run.processing_run_id
LEFT JOIN dim_entity entity
  ON entity.entity_id = regexp_replace(run.canonical_entity_id, '^.*/', '')
ORDER BY scene.acquisition_datetime DESC, artifact.derived_artifact_id, observation.metric
"""


def _missing_projection_view(exc: ProgrammingError) -> bool:
    message = str(getattr(exc, "orig", exc)).casefold()
    return "vw_satellite_products" in message and (
        "does not exist" in message or "undefinedtable" in message
    )


def _product_rows() -> list[dict[str, Any]]:
    database = engine()
    try:
        try:
            with database.connect() as connection:
                return [
                    dict(row)
                    for row in connection.execute(
                        text("SELECT * FROM vw_satellite_products ORDER BY acquisition_datetime DESC")
                    ).mappings()
                ]
        except ProgrammingError as exc:
            if not _missing_projection_view(exc):
                raise
        # Older private DWH snapshots can contain all source tables while
        # missing only the additive projection view. Read the same relation
        # directly so existing satellite products remain usable, and let the
        # next idempotent bootstrap create the view.
        with database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    text(_SATELLITE_PRODUCTS_FALLBACK_SQL)
                ).mappings()
            ]
    finally:
        database.dispose()


def _distinct_product_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    metric_priority = {
        "water_area_valid_aoi_km2": 0,
        "surface_water_area": 0,
        "water_fraction_valid": 1,
        "ndwi_mean": 2,
        "valid_coverage_fraction": 3,
        "scene_coverage_fraction": 4,
    }
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        artifact_id = str(row.get("derived_artifact_id") or "")
        if not artifact_id:
            continue
        current = selected.get(artifact_id)
        candidate_key = (
            metric_priority.get(str(row.get("metric") or ""), 99),
            str(row.get("metric") or ""),
            str(row.get("observation_id") or ""),
        )
        current_key = (
            metric_priority.get(str(current.get("metric") or ""), 99),
            str(current.get("metric") or ""),
            str(current.get("observation_id") or ""),
        ) if current else None
        if current is None or candidate_key < current_key:
            selected[artifact_id] = row
    return sorted(
        selected.values(),
        key=lambda row: (
            str(row.get("acquisition_datetime") or ""),
            str(row.get("derived_artifact_id") or ""),
        ),
        reverse=True,
    )


def _stable_product_id(artifact_id: str) -> str:
    digest = hashlib.sha256(f"satellite-product-v1|{artifact_id}".encode("utf-8")).hexdigest()
    return f"sat_{digest[:24]}"


def _active_fire_path() -> Path | None:
    configured = os.getenv("ACTIVE_FIRE_GEOJSON_PATH", "").strip()
    return Path(configured).expanduser().resolve() if configured else None


def _read_active_fire_payload() -> tuple[dict[str, Any] | None, str]:
    path = _active_fire_path()
    if path is None or not path.is_file():
        return None, "ACTIVE_FIRE_ARTIFACT_NOT_PUBLISHED"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, "ACTIVE_FIRE_ARTIFACT_INVALID"
    properties = payload.get("properties") if isinstance(payload, dict) else None
    required = ("provider", "collection", "acquisition_datetime", "source_url")
    if (
        payload.get("type") != "FeatureCollection"
        or not isinstance(payload.get("features"), list)
        or not isinstance(properties, dict)
        or any(not str(properties.get(key) or "").strip() for key in required)
        or _date_value(properties.get("acquisition_datetime")) is None
    ):
        return None, "ACTIVE_FIRE_ARTIFACT_PROVENANCE_INVALID"
    for feature in payload["features"]:
        geometry = feature.get("geometry") if isinstance(feature, dict) else None
        if not isinstance(geometry, dict) or geometry.get("type") not in {"Point", "MultiPoint"}:
            return None, "ACTIVE_FIRE_ARTIFACT_GEOMETRY_INVALID"
        coordinates = geometry.get("coordinates")
        points = [coordinates] if geometry.get("type") == "Point" else coordinates
        if not isinstance(points, list) or any(
            not isinstance(point, list)
            or len(point) < 2
            or not all(isinstance(value, (int, float)) for value in point[:2])
            for point in points
        ):
            return None, "ACTIVE_FIRE_ARTIFACT_GEOMETRY_INVALID"
        west, south, east, north = KAZAKHSTAN_BBOX
        if any(not (west <= point[0] <= east and south <= point[1] <= north) for point in points):
            return None, "ACTIVE_FIRE_ARTIFACT_OUTSIDE_KAZAKHSTAN"
    return payload, ""


def _active_fire_product() -> dict[str, Any] | None:
    payload, _ = _read_active_fire_payload()
    if payload is None:
        return None
    path = _active_fire_path()
    assert path is not None
    content = path.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    artifact_id = f"active-fire-{checksum[:16]}"
    properties = payload["properties"]
    return {
        "product_id": _stable_product_id(artifact_id),
        "product_type": "SATELLITE_ACTIVE_FIRE",
        "display_name": "Observed active fires",
        "acquisition_datetime": str(properties["acquisition_datetime"]),
        "enabled_by_default": True,
        "blockers": [],
        "warnings": [],
        "entity": {"entity_id": None, "canonical_name": "Kazakhstan", "status": "ACTIVE"},
        "quality": {
            "processing": "USABLE",
            "scientific_validation": "VALIDATED_PROVIDER_OBSERVATION",
            "scene_cloud_percent": None,
            "scene_coverage_fraction": None,
            "valid_pixel_fraction": None,
        },
        "processing": {
            "method": "PUBLISHED_PROVIDER_OBSERVATION",
            "method_version": str(properties.get("version") or "1"),
            "parameters_hash": None,
        },
        "roles": {
            "analysis_zone": {
                "role": "NATIONAL_OBSERVATION_LAYER",
                "wording": "Observed hotspots inside the published Kazakhstan artifact",
            },
            "active_fire_observations": {
                "role": "OBSERVED_ACTIVE_FIRE",
                "href": "/api/eo/observations/active-fires",
                "feature_count": len(payload["features"]),
            },
        },
        "artifact": {
            "artifact_id": artifact_id,
            "artifact_type": "ACTIVE_FIRE_GEOJSON",
            "checksum_sha256": checksum,
        },
        "provenance": {
            "provider": properties["provider"],
            "collection": properties["collection"],
            "source_url": properties["source_url"],
        },
    }


def active_fire_observations() -> dict[str, Any]:
    payload, blocker = _read_active_fire_payload()
    if payload is None:
        raise LookupError(blocker)
    return payload


def _entity_id(value: str | None) -> str | None:
    if not value:
        return None
    return value.rstrip("/").rsplit("/", 1)[-1]


def _extent_bbox(extent: Any) -> tuple[float, float, float, float] | None:
    if isinstance(extent, dict) and isinstance(extent.get("bbox"), (list, tuple)):
        values = extent["bbox"]
        if len(values) >= 4:
            return tuple(float(value) for value in values[:4])  # type: ignore[return-value]
    geometry = extent.get("geometry") if isinstance(extent, dict) and "geometry" in extent else extent
    if not isinstance(geometry, dict):
        return None
    coordinates = geometry.get("coordinates")
    points: list[tuple[float, float]] = []

    def visit(value):
        if (
            isinstance(value, (list, tuple))
            and len(value) >= 2
            and isinstance(value[0], (int, float))
            and isinstance(value[1], (int, float))
        ):
            points.append((float(value[0]), float(value[1])))
        elif isinstance(value, (list, tuple)):
            for item in value:
                visit(item)

    visit(coordinates)
    if not points:
        return None
    return (
        min(point[0] for point in points),
        min(point[1] for point in points),
        max(point[0] for point in points),
        max(point[1] for point in points),
    )


def _intersects(left, right) -> bool:
    return not (
        left[2] < right[0]
        or left[0] > right[2]
        or left[3] < right[1]
        or left[1] > right[3]
    )


def _date_value(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text_value = str(value or "")[:10]
    try:
        return date.fromisoformat(text_value)
    except ValueError:
        return None


def _product(row: dict[str, Any]) -> dict[str, Any]:
    artifact_id = str(row.get("derived_artifact_id") or "")
    entity_id = _entity_id(row.get("entity_id") or row.get("canonical_entity_id"))
    science = str(row.get("scientific_validation_status") or "UNKNOWN")
    processing = str(row.get("quality_status") or "UNKNOWN")
    valid_fraction = row.get("valid_coverage_fraction")
    blockers: list[str] = []
    warnings: list[str] = []
    if not row.get("entity_id") or row.get("entity_status") not in {None, "ACTIVE"}:
        blockers.append("CANONICAL_ENTITY_ORPHANED")
    if not science.startswith("VALIDATED"):
        blockers.append("SCIENTIFIC_VALIDATION_INCOMPLETE")
    if processing != "USABLE":
        blockers.append("PRODUCT_UNUSABLE")
    if valid_fraction is not None and float(valid_fraction) < 0.6:
        warnings.append("LOW_VALID_PIXEL_COVERAGE")
    scope = str(row.get("measurement_scope") or "ANALYSIS_ZONE_SURFACE_AREA")
    corridor = "CORRIDOR" in scope.upper()
    return {
        "product_id": _stable_product_id(artifact_id),
        "product_type": "SATELLITE_WATER_MASK",
        "display_name": "Satellite water extent",
        "acquisition_datetime": str(row.get("acquisition_datetime") or ""),
        "enabled_by_default": not blockers and not warnings,
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "entity": {
            "entity_id": entity_id,
            "canonical_name": row.get("canonical_name"),
            "status": row.get("entity_status") or "ORPHANED",
        },
        "quality": {
            "processing": processing,
            "scientific_validation": science,
            "scene_cloud_percent": row.get("cloud_cover_scene_percent"),
            "scene_coverage_fraction": row.get("scene_coverage_fraction"),
            "valid_pixel_fraction": valid_fraction,
        },
        "processing": {
            "method": (row.get("artifact_provenance") or {}).get("algorithm") or "NDWI",
            "method_version": row.get("method_version"),
            "parameters_hash": row.get("parameters_hash"),
            "processing_run_id": row.get("processing_run_id"),
        },
        "roles": {
            "scene_footprint": {
                "role": "SCENE_FOOTPRINT",
                "scene_id": row.get("scene_id"),
                "geometry": row.get("spatial_extent"),
            },
            "analysis_zone": {
                "role": "BOUNDED_RIVER_ANALYSIS_CORRIDOR" if corridor else "BOUNDED_ANALYSIS_ZONE",
                "spatial_id": row.get("aoi_spatial_id"),
                "checksum": row.get("aoi_checksum"),
                "wording": (
                    "Bounded river analysis corridor — not the full river area"
                    if corridor
                    else "Validated bounded analysis zone"
                ),
            },
            "physical_waterbody": {
                "role": "PHYSICAL_WATERBODY",
                "available": False,
                "note": "Requested separately from the canonical GIS representation",
            },
            "water_mask": {
                "role": "DERIVED_WATER_MASK",
                "href": f"/api/eo/artifacts/{artifact_id}",
            },
            "surface_area_observation": {
                "role": "SATELLITE_OBSERVATION",
                "quantity": "SURFACE_AREA_NOT_VOLUME",
                "metric": row.get("metric"),
                "value": row.get("value"),
                "unit": row.get("unit"),
                "definition": row.get("definition"),
                "denominator": row.get("denominator"),
            },
        },
        "artifact": {
            "artifact_id": artifact_id,
            "artifact_type": row.get("artifact_type"),
            "checksum_sha256": row.get("artifact_checksum_sha256"),
        },
        "provenance": {
            "provider": row.get("provider"),
            "collection": row.get("collection"),
            "source_asset_id": row.get("source_asset_id"),
            "source_url": row.get("source_url"),
            "artifact": row.get("artifact_provenance") or {},
            "run": row.get("run_provenance") or {},
        },
        "_bbox": _extent_bbox(row.get("spatial_extent")),
    }


def _layer_availability(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    definitions = (
        ("satellite_water_extent", "SATELLITE_WATER_MASK", "SATELLITE_WATER_PRODUCT_NOT_PUBLISHED"),
        ("active_fire_observations", "SATELLITE_ACTIVE_FIRE", "ACTIVE_FIRE_ARTIFACT_NOT_PUBLISHED"),
    )
    result: list[dict[str, Any]] = []
    for layer_id, product_type, default_blocker in definitions:
        candidates = [item for item in items if item["product_type"] == product_type]
        validated = [item for item in candidates if not item["blockers"]]
        preliminary = [
            item for item in candidates
            if item["quality"].get("processing") == "USABLE"
            and set(item["blockers"]) == {"SCIENTIFIC_VALIDATION_INCOMPLETE"}
        ]
        products = validated or preliminary
        products.sort(key=lambda item: (item["acquisition_datetime"], item["product_id"]), reverse=True)
        blocker = ""
        state = "AVAILABLE" if validated else "PRELIMINARY" if preliminary else "BLOCKED"
        if state == "PRELIMINARY":
            blocker = "SCIENTIFIC_VALIDATION_INCOMPLETE"
        elif not products:
            if product_type == "SATELLITE_ACTIVE_FIRE":
                _, blocker = _read_active_fire_payload()
            blocker = blocker or default_blocker
        latest = products[0] if products else None
        provenance = sorted({
            (str(item["provenance"].get("provider") or ""), str(item["provenance"].get("collection") or ""))
            for item in products
        })
        result.append({
            "layer_id": layer_id,
            "state": state,
            "product_count": len(products),
            "latest_acquisition_datetime": latest["acquisition_datetime"] if latest else None,
            "blockers": [] if state == "AVAILABLE" else [blocker],
            "quality": latest["quality"] if latest else None,
            "provenance": [
                {"provider": provider or None, "collection": collection or None}
                for provider, collection in provenance
            ],
        })
    return result


def satellite_product_catalog(
    entity_id: str | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    if bbox and not (-180 <= bbox[0] < bbox[2] <= 180 and -90 <= bbox[1] < bbox[3] <= 90):
        raise ValueError("INVALID_SATELLITE_BBOX")
    start_date = date.fromisoformat(start) if start else None
    end_date = date.fromisoformat(end) if end else None
    if start_date and end_date and start_date > end_date:
        raise ValueError("INVALID_SATELLITE_DATE_RANGE")
    wanted_entity = _entity_id(entity_id)
    items: list[dict[str, Any]] = []
    for raw in _distinct_product_rows(_product_rows()):
        if raw.get("quality_status") != "USABLE":
            continue
        product = _product(raw)
        acquired = _date_value(raw.get("acquisition_datetime"))
        if wanted_entity and product["entity"]["entity_id"] != wanted_entity:
            continue
        if start_date and (acquired is None or acquired < start_date):
            continue
        if end_date and (acquired is None or acquired > end_date):
            continue
        if bbox and (product["_bbox"] is None or not _intersects(product["_bbox"], bbox)):
            continue
        product.pop("_bbox", None)
        items.append(product)
    if not wanted_entity:
        fire_product = _active_fire_product()
        if fire_product is not None:
            acquired = _date_value(fire_product["acquisition_datetime"])
            if not start_date or (acquired is not None and acquired >= start_date):
                if not end_date or (acquired is not None and acquired <= end_date):
                    if bbox is None or _intersects(KAZAKHSTAN_BBOX, bbox):
                        items.append(fire_product)
    items.sort(key=lambda item: (item["acquisition_datetime"], item["product_id"]), reverse=True)
    return {
        "schema_version": 2,
        "title": "Satellite products",
        "items": items,
        "total": len(items),
        "read_only": True,
        "layer_availability": _layer_availability(items),
    }


def satellite_product(product_id: str) -> dict[str, Any]:
    if not product_id.startswith("sat_") or len(product_id) != 28:
        raise ValueError("INVALID_SATELLITE_PRODUCT_ID")
    for raw in _distinct_product_rows(_product_rows()):
        candidate = _product(raw)
        if candidate["product_id"] == product_id:
            candidate.pop("_bbox", None)
            return candidate
    fire_product = _active_fire_product()
    if fire_product and fire_product["product_id"] == product_id:
        return fire_product
    raise LookupError("SATELLITE_PRODUCT_NOT_FOUND")
