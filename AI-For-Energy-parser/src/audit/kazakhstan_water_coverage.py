"""Coverage accounting for the national water publication pipeline."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from src.scope.hydro_scope import BASIN_IDS, normalize_basin_id


_CATEGORIES = (
    "reference_features",
    "canonical_entities",
    "observation_linked_objects",
    "topology_linked_objects",
    "unresolved_records",
)


def _basins(record: dict[str, Any]) -> set[str]:
    values: list[object] = []
    if record.get("basin_id"):
        values.append(record["basin_id"])
    raw = record.get("basin_ids")
    if isinstance(raw, (list, tuple, set)):
        values.extend(raw)
    result = set()
    for value in values:
        normalized = normalize_basin_id(str(value)) or str(value).strip().upper()
        if normalized in BASIN_IDS:
            result.add(normalized)
    return result


def _record_id(record: dict[str, Any], candidates: tuple[str, ...], index: int) -> str:
    for key in candidates:
        value = str(record.get(key) or "").strip()
        if value:
            return value
    return f"anonymous:{index}"


def _count_category(
    report: dict[str, dict[str, int]],
    records: Iterable[dict[str, Any]],
    *,
    category: str,
    id_fields: tuple[str, ...],
) -> set[str]:
    all_ids: set[str] = set()
    by_basin: dict[str, set[str]] = {basin_id: set() for basin_id in BASIN_IDS}
    for index, record in enumerate(records):
        identifier = _record_id(record, id_fields, index)
        all_ids.add(identifier)
        for basin_id in _basins(record):
            by_basin[basin_id].add(identifier)
    for basin_id, identifiers in by_basin.items():
        report[basin_id][category] = len(identifiers)
    return all_ids


def build_coverage_report(
    *,
    reference_features: Iterable[dict[str, Any]] = (),
    canonical_entities: Iterable[dict[str, Any]] = (),
    observations: Iterable[dict[str, Any]] = (),
    topology_relations: Iterable[dict[str, Any]] = (),
    unresolved_records: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Count real records by contract; missing inputs remain explicit zeros."""

    basin_report = {
        basin_id: {category: 0 for category in _CATEGORIES}
        for basin_id in sorted(BASIN_IDS)
    }
    reference_ids = _count_category(
        basin_report,
        reference_features,
        category="reference_features",
        id_fields=("reference_feature_id", "source_feature_id", "id"),
    )
    canonical_ids = _count_category(
        basin_report,
        canonical_entities,
        category="canonical_entities",
        id_fields=("entity_id", "canonical_entity_id", "id"),
    )
    observation_ids = _count_category(
        basin_report,
        observations,
        category="observation_linked_objects",
        id_fields=("entity_id", "station_entity_id", "canonical_entity_id"),
    )

    topology_records = list(topology_relations)
    topology_ids: set[str] = set()
    topology_by_basin: dict[str, set[str]] = {basin_id: set() for basin_id in BASIN_IDS}
    for index, relation in enumerate(topology_records):
        endpoints = {
            str(value).strip()
            for value in (
                relation.get("subject_id"),
                relation.get("object_id"),
                relation.get("upstream_reference_feature_id"),
                relation.get("downstream_reference_feature_id"),
            )
            if str(value or "").strip()
        }
        if not endpoints:
            endpoints = {f"anonymous-topology:{index}"}
        topology_ids.update(endpoints)
        for basin_id in _basins(relation):
            topology_by_basin[basin_id].update(endpoints)
    for basin_id, identifiers in topology_by_basin.items():
        basin_report[basin_id]["topology_linked_objects"] = len(identifiers)

    unresolved = list(unresolved_records)
    unresolved_ids = _count_category(
        basin_report,
        unresolved,
        category="unresolved_records",
        id_fields=("record_id", "reference_feature_id", "entity_id", "id"),
    )
    blockers = Counter(
        str(record.get("blocker") or "UNSPECIFIED_BLOCKER").strip()
        for record in unresolved
    )
    unassigned = sum(not _basins(record) for record in unresolved)
    totals = {
        "reference_features": len(reference_ids),
        "canonical_entities": len(canonical_ids),
        "observation_linked_objects": len(observation_ids),
        "topology_linked_objects": len(topology_ids),
        "unresolved_records": len(unresolved_ids),
    }
    populated = sum(totals.values())
    missing_reference_basins = [
        basin_id
        for basin_id in sorted(BASIN_IDS)
        if basin_report[basin_id]["reference_features"] == 0
    ]
    status = (
        "EMPTY"
        if populated == 0
        else "PARTIAL"
        if missing_reference_basins or unresolved_ids
        else "READY"
    )
    return {
        "schema_version": "kz-water-coverage-v1",
        "coverage_status": status,
        "basins": basin_report,
        "totals": totals,
        "missing_reference_basins": missing_reference_basins,
        "unassigned_unresolved_records": unassigned,
        "unresolved_by_blocker": dict(sorted(blockers.items())),
    }
