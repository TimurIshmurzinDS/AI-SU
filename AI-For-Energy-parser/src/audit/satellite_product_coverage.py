"""Read-only national coverage audit for analyst-facing satellite products."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable, Mapping, Any

from src.scope.hydro_scope import BASIN_IDS, normalize_basin_id


Row = Mapping[str, Any]


def _entity_id(row: Row) -> str | None:
    value = row.get("entity_id") or row.get("canonical_entity_id")
    return str(value).strip() if value else None


def _basins(row: Row) -> set[str]:
    raw = row.get("basin_ids")
    values = raw if isinstance(raw, (list, tuple, set)) else [raw or row.get("basin_id")]
    return {basin for value in values if (basin := normalize_basin_id(str(value or "")))}


def _quality(row: Row) -> Mapping[str, Any]:
    value = row.get("quality")
    return value if isinstance(value, Mapping) else {}


def audit_satellite_coverage(
    *,
    basin_entities: Iterable[Row],
    canonical_entities: Iterable[Row],
    aois: Iterable[Row],
    scenes: Iterable[Row],
    products: Iterable[Row],
    blockers: Iterable[Row],
    provider_available: bool,
) -> dict[str, Any]:
    """Return deterministic coverage facts without triggering discovery or processing."""

    canonical = [dict(row) for row in canonical_entities]
    aoi_rows = [dict(row) for row in aois]
    scene_rows = [dict(row) for row in scenes]
    product_rows = [dict(row) for row in products]
    blocker_rows = [dict(row) for row in blockers]
    membership_rows = [dict(row) for row in basin_entities]

    entity_ids = {_entity_id(row) for row in canonical} - {None}
    memberships: dict[str, set[str]] = defaultdict(set)
    for row in canonical + membership_rows:
        entity_id = _entity_id(row)
        if entity_id:
            memberships[entity_id].update(_basins(row))

    valid_aoi_entities = {
        entity_id
        for row in aoi_rows
        if (entity_id := _entity_id(row)) in entity_ids
        and str(row.get("validation_status") or row.get("status") or "VALIDATED").upper()
        in {"VALIDATED", "ACTIVE", "READY"}
    }
    entities_with_any_aoi = {
        entity_id for row in aoi_rows if (entity_id := _entity_id(row)) in entity_ids
    }

    product_id_counts = Counter(
        str(row.get("artifact_id") or row.get("product_id"))
        for row in product_rows
        if row.get("artifact_id") or row.get("product_id")
    )
    duplicates = [
        {"artifact_id": artifact_id, "occurrences": count}
        for artifact_id, count in sorted(product_id_counts.items())
        if count > 1
    ]
    unique_products: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(product_rows):
        product_id = str(row.get("artifact_id") or row.get("product_id") or f"missing-{index}")
        unique_products.setdefault(product_id, row)

    orphan_product_ids = sorted(
        product_id for product_id, row in unique_products.items()
        if _entity_id(row) not in entity_ids
    )

    basin_report: dict[str, dict[str, int]] = {}
    for basin_id in sorted(BASIN_IDS):
        basin_entity_ids = {
            entity_id for entity_id in entity_ids if basin_id in memberships.get(entity_id, set())
        }
        basin_scenes = {
            str(row.get("scene_id"))
            for row in scene_rows
            if _entity_id(row) in basin_entity_ids and row.get("scene_id")
        }
        basin_products = {
            product_id: row for product_id, row in unique_products.items()
            if _entity_id(row) in basin_entity_ids
        }
        usable = {
            product_id for product_id, row in basin_products.items()
            if str(row.get("quality_status") or _quality(row).get("processing") or "").upper()
            == "USABLE"
        }
        validated = {
            product_id for product_id, row in basin_products.items()
            if str(
                row.get("scientific_validation_status")
                or _quality(row).get("scientific_validation")
                or ""
            ).upper().startswith("VALIDATED")
        } & usable
        basin_blockers = [
            row for row in blocker_rows
            if row.get("basin_id") == basin_id or _entity_id(row) in basin_entity_ids
        ]
        basin_report[basin_id] = {
            "canonical_entities": len(basin_entity_ids),
            "aoi_ready_entities": len(basin_entity_ids & valid_aoi_entities),
            "discovered_scenes": len(basin_scenes),
            "processed_products": len(basin_products),
            "usable_products": len(usable),
            "scientifically_validated_products": len(validated),
            "blocker_count": len(basin_blockers),
        }

    zero_coverage = sorted(
        basin_id for basin_id, counts in basin_report.items()
        if counts["usable_products"] == 0
    )
    missing_aoi = sorted(entity_ids - entities_with_any_aoi)
    readiness_blockers: list[str] = []
    if not provider_available:
        readiness_blockers.append("SATELLITE_PROVIDER_UNAVAILABLE")
    if zero_coverage:
        readiness_blockers.append("BASIN_USABLE_PRODUCT_COVERAGE_INCOMPLETE")
    if missing_aoi:
        readiness_blockers.append("CANONICAL_ENTITIES_MISSING_AOI")
    if duplicates:
        readiness_blockers.append("DUPLICATE_PRODUCT_ARTIFACTS")
    if orphan_product_ids:
        readiness_blockers.append("ORPHAN_SATELLITE_PRODUCTS")

    return {
        "schema_version": 1,
        "scope": "KAZAKHSTAN_EIGHT_WATER_BASINS",
        "provider_available": bool(provider_available),
        "basins": basin_report,
        "zero_coverage_basins": zero_coverage,
        "duplicates": duplicates,
        "orphan_product_ids": orphan_product_ids,
        "missing_aoi_entity_ids": missing_aoi,
        "blockers": blocker_rows,
        "readiness": {
            "state": "READY" if not readiness_blockers else "NOT_READY",
            "blockers": readiness_blockers,
            "ready_basin_count": len(BASIN_IDS) - len(zero_coverage),
            "required_basin_count": len(BASIN_IDS),
        },
    }
