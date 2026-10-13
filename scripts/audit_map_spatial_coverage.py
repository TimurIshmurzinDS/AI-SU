"""Entity-level application map and spatial publication funnel audit."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.analytics.map_service import map_features
from backend.analytics.service import engine

PARSER = ROOT / "AI-For-Energy-parser"
ENTITIES = PARSER / "storage/canonical/entities.jsonl"
SPATIAL = PARSER / "storage/bronze/spatial_representations"
SNAPSHOT = ROOT / "backend/data/processed/application_snapshot.json"
QGIS = ROOT / "qgis/data/generated"
IRI_PREFIX = "https://aiforenergy.kz/id/entity/"
IRI_ID = re.compile(r"https://aiforenergy\.kz/id/entity/([A-Za-z0-9_-]+)$")
MAP_TYPES = {"hydrological_station", "hydropower_plant", "river", "lake", "reservoir"}
CATEGORY_BY_TYPE = {
    "hydrological_station": "station", "hydropower_plant": "hpp",
    "river": "river", "lake": "lake", "reservoir": "reservoir",
}
FRONTEND_CATEGORIES = {*CATEGORY_BY_TYPE.values(), "river_point"}


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def _valid_coordinate(metadata: dict[str, Any]) -> bool:
    try:
        lat, lon = float(metadata.get("latitude")), float(metadata.get("longitude"))
    except (TypeError, ValueError):
        return False
    return -90 <= lat <= 90 and -180 <= lon <= 180


def _names(entity: dict[str, Any]) -> set[str]:
    values = [entity.get("canonical_name"), *(entity.get("aliases") or [])]
    return {re.sub(r"[^\w]+", " ", str(value).casefold()).strip()
            for value in values if value}


def _qgis_ids() -> tuple[set[str], dict[str, int]]:
    ids: set[str] = set()
    counts: dict[str, int] = {}
    for category in (*CATEGORY_BY_TYPE.values(), "river_point", "other"):
        document = _load_json(QGIS / f"{category}.geojson", {})
        features = document.get("features") or []
        counts[category] = len(features)
        for feature in features:
            properties = feature.get("properties") or {}
            raw = properties.get("canonical_entity_id")
            if raw:
                ids.add(str(raw))
                continue
            match = IRI_ID.fullmatch(str(properties.get("iri") or ""))
            if match:
                ids.add(match.group(1))
    network = _load_json(QGIS / "semantic_relation_links.geojson", {})
    counts["semantic_relation_links"] = len(network.get("features") or [])
    return ids, counts


def _blocker(row: dict[str, Any]) -> str | None:
    if row["entity_type"] not in MAP_TYPES:
        return "NON_MAPPABLE_ENTITY_TYPE"
    if str(row["application_status"]).upper() not in {"ACTIVE", "IN_SCOPE"}:
        return "OUT_OF_SCOPE"
    if row["backend_api_present"] and not row["frontend_present"]:
        return "FRONTEND_FILTERING_ERROR"
    if row["backend_api_present"] and not row["application_snapshot_present"]:
        return "SNAPSHOT_PROJECTION_MISSING"
    if row["backend_api_present"] and not row["qgis_export_present"]:
        return "QGIS_EXPORT_MISSING"
    if row["backend_api_present"]:
        return None
    metadata = row["canonical_metadata"]
    if metadata.get("coordinate_conflict") or metadata.get("conflicting_coordinates"):
        return "CONFLICTING_COORDINATES"
    if metadata.get("coordinate_ambiguous") or metadata.get("ambiguous_coordinates"):
        return "AMBIGUOUS_COORDINATES"
    if row["coordinates_present"] or row["physical_geometry_present"]:
        return "APPLICATION_PROJECTION_MISSING"
    if row["entity_type"] in {"hydrological_station", "hydropower_plant"}:
        return "NO_SOURCE_COORDINATES"
    return "SPATIAL_REGISTRY_MISSING"


def build() -> dict[str, Any]:
    canonical = {
        item["entity_id"]: item
        for item in map(json.loads, ENTITIES.open(encoding="utf-8"))
    }
    with engine().connect() as connection:
        application = [dict(row._mapping) for row in connection.execute(text("""
            SELECT e.entity_id,e.entity_type,e.canonical_name,e.status,e.metadata
            FROM bridge_hydro_scope_entity b JOIN dim_entity e ON e.entity_id=b.entity_id
            ORDER BY e.entity_type,e.canonical_name,e.entity_id
        """))]

    spatial_by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for path in sorted(SPATIAL.glob("spatial-*.json")):
        document = _load_json(path, {})
        match = IRI_ID.fullmatch(str(document.get("canonical_entity_iri") or ""))
        if match:
            spatial_by_id[match.group(1)].append(document)

    payload = map_features(limit=7000)
    backend_by_id = {
        str(feature["canonical_entity_id"]): feature
        for feature in payload.get("features", []) if feature.get("canonical_entity_id")
    }
    application_ids = {str(item["entity_id"]) for item in application}
    backend_non_application = [
        {
            "canonical_id": str(feature.get("canonical_entity_id")),
            "label": feature.get("label"), "category": feature.get("category"),
            "source_kind": feature.get("source_kind"), "source": feature.get("source"),
        }
        for feature in payload.get("features", [])
        if feature.get("canonical_entity_id") not in application_ids
    ]
    for extra in backend_non_application:
        external = canonical.get(extra["canonical_id"], {})
        external_names = _names(external)
        external_type = str(external.get("entity_type") or "")
        extra["possible_application_identity_matches"] = [
            {
                "canonical_id": entity_id,
                "canonical_name": canonical.get(entity_id, {}).get("canonical_name"),
                "shared_names": sorted(external_names & _names(canonical.get(entity_id, {}))),
            }
            for entity_id in sorted(application_ids)
            if canonical.get(entity_id, {}).get("entity_type") == external_type
            and external_names & _names(canonical.get(entity_id, {}))
        ]
    qgis_ids, qgis_counts = _qgis_ids()
    snapshot = _load_json(SNAPSHOT, {})
    snapshot_gis = ((snapshot.get("stores") or {}).get("gis") or {})
    snapshot_ids = set(snapshot_gis.get("canonical_entity_ids") or [])
    inferred_snapshot = False
    if not snapshot_ids and snapshot_gis.get("features") == payload.get("count"):
        old_counts = snapshot_gis.get("counts") or {}
        if all(int(old_counts.get(key, 0)) == int(value)
               for key, value in (payload.get("categories") or {}).items()):
            snapshot_ids = set(backend_by_id)
            inferred_snapshot = True

    rows: list[dict[str, Any]] = []
    for item in application:
        entity_id = str(item["entity_id"])
        entity = canonical.get(entity_id, {})
        metadata = dict(item.get("metadata") or {})
        metadata.update({key: value for key, value in (entity.get("metadata") or {}).items()
                         if value is not None})
        representations = spatial_by_id.get(entity_id, [])
        physical = [doc for doc in representations
                    if doc.get("geometry_role") == "PHYSICAL_GEOMETRY"]
        validated = [doc for doc in physical if doc.get("validation_status") == "VALIDATED"]
        backend = backend_by_id.get(entity_id)
        row = {
            "canonical_id": entity_id,
            "canonical_name": entity.get("canonical_name") or str(item["canonical_name"]),
            "entity_type": str(item["entity_type"]),
            "application_status": str(item.get("status") or metadata.get("scope_status") or "UNKNOWN"),
            "coordinates_present": _valid_coordinate(metadata),
            "physical_geometry_present": bool(physical),
            "geometry_role": sorted({str(doc.get("geometry_role")) for doc in representations}),
            "geometry_validated": bool(validated),
            "geometry_source": sorted({str(doc.get("source_dataset")) for doc in validated}),
            "spatial_registry_present": bool(representations),
            "application_snapshot_present": entity_id in snapshot_ids,
            "qgis_export_present": entity_id in qgis_ids,
            "backend_api_present": backend is not None,
            "frontend_present": bool(backend and backend.get("category") in FRONTEND_CATEGORIES),
            "backend_category": backend.get("category") if backend else None,
            "backend_source_kind": backend.get("source_kind") if backend else None,
            "canonical_metadata": metadata,
        }
        row["blocker"] = _blocker(row)
        if row["geometry_validated"]:
            row["spatial_blocker"] = None
        elif row["physical_geometry_present"]:
            row["spatial_blocker"] = "GEOMETRY_NOT_VALIDATED"
        elif row["entity_type"] == "river":
            row["spatial_blocker"] = "NO_SOURCE_BACKED_PHYSICAL_GEOMETRY"
        elif row["entity_type"] == "lake":
            row["spatial_blocker"] = "NO_CONFIDENT_POLYGON_IDENTITY_MATCH"
        elif row["entity_type"] in {"hydrological_station", "hydropower_plant"}:
            row["spatial_blocker"] = "NO_SOURCE_COORDINATES"
        else:
            row["spatial_blocker"] = "NO_SOURCE_GEOMETRY"
        rows.append(row)

    funnel: dict[str, dict[str, int]] = {}
    for entity_type in CATEGORY_BY_TYPE:
        typed = [row for row in rows if row["entity_type"] == entity_type]
        funnel[entity_type] = {
            "canonical": len(typed),
            "coordinates_present": sum(row["coordinates_present"] for row in typed),
            "with_physical_geometry": sum(row["physical_geometry_present"] for row in typed),
            "validated_physical_geometry": sum(row["geometry_validated"] for row in typed),
            "application_snapshot": sum(row["application_snapshot_present"] for row in typed),
            "qgis_export": sum(row["qgis_export_present"] for row in typed),
            "backend_api": sum(row["backend_api_present"] for row in typed),
            "frontend_rendered": sum(row["frontend_present"] for row in typed),
            "representative_point": sum(
                row["backend_category"] == "river_point" for row in typed
            ),
            "blocked": sum(
                row["spatial_blocker"] is not None
                and row["backend_category"] != "river_point"
                for row in typed
            ),
        }
    missing = [row for row in rows if row["entity_type"] in MAP_TYPES and not row["frontend_present"]]
    invariants = {
        "river_physical_is_line": all(
            doc.get("geometry_type") in {"LineString", "MultiLineString"}
            for docs in spatial_by_id.values() for doc in docs
            if doc.get("validation_status") == "VALIDATED"
            and doc.get("geometry_role") == "PHYSICAL_GEOMETRY"
            and doc.get("entity_type") == "river"
        ),
        "representative_point_not_physical": all(
            feature.get("geometry_role") == "REPRESENTATIVE_POINT"
            and feature.get("geometry_type") == "Point"
            for feature in payload.get("features", [])
            if feature.get("category") == "river_point"
        ),
        "point_entities_have_source_asset_provenance": all(
            doc.get("source_asset_id") and doc.get("source_checksum")
            for docs in spatial_by_id.values() for doc in docs
            if doc.get("validation_status") == "VALIDATED"
            and doc.get("geometry_role") == "PHYSICAL_GEOMETRY"
            and doc.get("entity_type") in {"station", "hpp"}
        ),
        "application_scope_only": not backend_non_application,
        "backend_qgis_reconciled": all(
            int((payload.get("categories") or {}).get(category, 0)) == int(qgis_counts.get(category, 0))
            for category in FRONTEND_CATEGORIES | {"lake", "reservoir", "hpp", "station"}
        ),
        "semantic_overlay_not_physical": all(
            link.get("geometry_semantics") in {
                "SEMANTIC_RELATION", "ANALYTICAL_RELATION_PATH"
            }
            and link.get("not_physical_infrastructure") is True
            for link in payload.get("network_links", [])
        ),
    }
    return {
        "schema": "ai-energy-map-spatial-coverage/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "application_entities": len(rows),
        "mappable_application_entities": sum(row["entity_type"] in MAP_TYPES for row in rows),
        "funnel": funnel,
        "backend": {
            "count": payload.get("count"), "categories": payload.get("categories"),
            "dwh_count": payload.get("dwh_count"), "graph_count": payload.get("graph_count"),
            "spatial_count": payload.get("spatial_count"),
            "network_link_count": payload.get("network_link_count"),
            "graph_error": payload.get("graph_error"),
            "non_application_features": backend_non_application,
        },
        "application_snapshot": {
            "snapshot_id": snapshot.get("snapshot_id"),
            "entity_ids_present": len(snapshot_ids),
            "entity_membership_inferred_from_matching_aggregate": inferred_snapshot,
        },
        "qgis_counts": qgis_counts,
        "matrix": {
            entity_type: {
                "CANONICAL": values["canonical"],
                "SOURCE_COORDINATES_OR_GEOMETRY": values["coordinates_present"]
                    if entity_type in {"hydrological_station", "hydropower_plant"}
                    else values["validated_physical_geometry"],
                "SPATIAL_REGISTRY": sum(
                    row["spatial_registry_present"] for row in rows
                    if row["entity_type"] == entity_type
                ),
                "VALIDATED_PHYSICAL_GEOMETRY": values["validated_physical_geometry"],
                "REPRESENTATIVE_POINT": values["representative_point"],
                "APPLICATION_MAP": values["backend_api"],
                "QGIS": values["qgis_export"],
                "BLOCKED": values["blocked"],
            }
            for entity_type, values in funnel.items()
        },
        "invariants": invariants,
        "blocker_counts": dict(Counter(row["blocker"] for row in missing)),
        "missing_from_frontend": missing,
        "entities": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--label", default="before")
    args = parser.parse_args()
    payload = build()
    payload["label"] = args.label
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in (
        "funnel", "backend", "application_snapshot", "qgis_counts", "blocker_counts"
    )}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
