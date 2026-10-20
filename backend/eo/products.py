"""Analyst-facing, read-only projection of persisted satellite products."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Any

from sqlalchemy import text

from backend.analytics.service import engine


def _product_rows() -> list[dict[str, Any]]:
    database = engine()
    try:
        with database.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    text("SELECT * FROM vw_satellite_products ORDER BY acquisition_datetime DESC")
                ).mappings()
            ]
    finally:
        database.dispose()


def _stable_product_id(artifact_id: str) -> str:
    digest = hashlib.sha256(f"satellite-product-v1|{artifact_id}".encode("utf-8")).hexdigest()
    return f"sat_{digest[:24]}"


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
    for raw in _product_rows():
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
    items.sort(key=lambda item: (item["acquisition_datetime"], item["product_id"]), reverse=True)
    return {
        "schema_version": 1,
        "title": "Satellite products",
        "items": items,
        "total": len(items),
        "read_only": True,
    }


def satellite_product(product_id: str) -> dict[str, Any]:
    if not product_id.startswith("sat_") or len(product_id) != 28:
        raise ValueError("INVALID_SATELLITE_PRODUCT_ID")
    for raw in _product_rows():
        candidate = _product(raw)
        if candidate["product_id"] == product_id:
            candidate.pop("_bbox", None)
            return candidate
    raise LookupError("SATELLITE_PRODUCT_NOT_FOUND")
