"""Emit reproducible coverage metrics for the active Ile-Balkhash projection."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path.insert(0, str(PARSER_ROOT))

from src.canonical.entity_registry import EntityRegistry  # noqa: E402
from src.dwh.config import DWHConfig  # noqa: E402
from src.dwh.db import connect  # noqa: E402


def _has_coordinates(entity) -> bool:
    metadata = entity.metadata or {}
    return metadata.get("latitude") is not None and metadata.get("longitude") is not None


def _layer_count(name: str) -> int:
    path = ROOT / "qgis" / "data" / "generated" / f"{name}.geojson"
    if not path.is_file():
        return 0
    return len(json.loads(path.read_text(encoding="utf-8")).get("features", []))


def audit() -> dict:
    entities = EntityRegistry(PARSER_ROOT / "storage/canonical/entities.jsonl").all()
    active = [item for item in entities if not (item.metadata or {}).get("human_graph_hidden")]
    stations = [item for item in entities if item.entity_type == "hydrological_station"]
    active_stations = [item for item in active if item.entity_type == "hydrological_station"]
    hpps = [item for item in active if item.entity_type == "hydropower_plant"]

    semantic_path = PARSER_ROOT / "storage/graph/export/semantic.nt"
    semantic = semantic_path.read_text(encoding="utf-8") if semantic_path.is_file() else ""
    kg_ids = set(re.findall(r"https://aiforenergy\.kz/id/entity/(ent_[A-Za-z0-9_-]+)", semantic))
    provenance_path = PARSER_ROOT / "storage/graph/export/provenance.nt"

    dwh = {}
    with connect(DWHConfig.from_env()) as conn:
        with conn.cursor() as cur:
            queries = {
                "stations_total": "SELECT COUNT(*) FROM dim_hydrological_station",
                "stations_in_scope": """
                    SELECT COUNT(*) FROM dim_hydrological_station s
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
                """,
                "stations_with_coordinates": """
                    SELECT COUNT(*) FROM dim_hydrological_station s
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
                    WHERE s.latitude IS NOT NULL AND s.longitude IS NOT NULL
                """,
                "stations_with_observations": """
                    SELECT COUNT(DISTINCT s.station_entity_id)
                    FROM dim_hydrological_station s
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
                    JOIN fact_observation f ON f.entity_id=s.station_entity_id
                """,
                "observations_in_scope": "SELECT COUNT(*) FROM vw_hydro_scope_observations",
                "hpp_in_scope": """
                    SELECT COUNT(*) FROM dim_energy_facility f
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
                """,
                "hpp_with_coordinates": """
                    SELECT COUNT(*) FROM dim_energy_facility f
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
                    WHERE f.latitude IS NOT NULL AND f.longitude IS NOT NULL
                """,
                "hpp_with_capacity": """
                    SELECT COUNT(*) FROM dim_energy_facility f
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
                    WHERE f.capacity_mw IS NOT NULL
                """,
                "hpp_with_generation": """
                    SELECT COUNT(DISTINCT f.entity_id)
                    FROM fact_observation f
                    JOIN dim_entity e ON e.entity_id=f.entity_id
                    JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
                    JOIN dim_parameter p ON p.parameter_id=f.parameter_id
                    WHERE e.entity_type='hydropower_plant'
                      AND (
                        LOWER(p.parameter_name) LIKE '%generation%'
                        OR LOWER(p.parameter_name) LIKE '%выработ%'
                        OR LOWER(f.domain) LIKE '%generation%'
                      )
                """,
                "scope_entities": "SELECT COUNT(*) FROM bridge_hydro_scope_entity",
            }
            for key, query in queries.items():
                cur.execute(query)
                dwh[key] = int(cur.fetchone()[0])

    active_types = {}
    for entity in active:
        active_types[entity.entity_type] = active_types.get(entity.entity_type, 0) + 1

    active_ids = {item.entity_id for item in active}
    spatial_documents = []
    spatial_root = PARSER_ROOT / "storage/bronze/spatial_representations"
    for path in spatial_root.glob("spatial-*.json") if spatial_root.exists() else []:
        try:
            spatial_documents.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    active_physical = {
        str(document.get("canonical_entity_iri") or "").rsplit("/", 1)[-1]
        for document in spatial_documents
        if document.get("geometry_role") == "PHYSICAL_GEOMETRY"
        and document.get("validation_status") == "VALIDATED"
        and str(document.get("canonical_entity_iri") or "").rsplit("/", 1)[-1] in active_ids
    }
    eo_ready = {
        str(document.get("canonical_entity_iri") or "").rsplit("/", 1)[-1]
        for document in spatial_documents
        if document.get("geometry_role") == "EO_ANALYSIS_ZONE"
        and document.get("validation_status") == "VALIDATED"
        and str(document.get("canonical_entity_iri") or "").rsplit("/", 1)[-1] in active_ids
    }
    eo_root = PARSER_ROOT / "storage/bronze/manifests/earth_observation"
    eo_artifacts = list(eo_root.glob("eo-*.json")) if eo_root.exists() else []

    return {
        "canonical": {
            "entities_total_preserved": len(entities),
            "application_entities": len(active),
            "reference_only_entities": sum(
                bool((item.metadata or {}).get("reference_layer_only")) for item in entities
            ),
            "application_by_type": dict(sorted(active_types.items())),
        },
        "stations": {
            "canonical_total": len(stations),
            "application_scope": len(active_stations),
            "with_coordinates": sum(_has_coordinates(item) for item in active_stations),
            "with_aliases": sum(bool(item.aliases) for item in active_stations),
            "in_kg": sum(item.entity_id in kg_ids for item in active_stations),
            "spatially_unresolved": sum(not _has_coordinates(item) for item in active_stations),
            "on_map": _layer_count("station"),
        },
        "hpp": {
            "application_scope": len(hpps),
            "with_coordinates": sum(_has_coordinates(item) for item in hpps),
            "with_capacity": sum((item.metadata or {}).get("capacity_mw") is not None for item in hpps),
            "in_kg": sum(item.entity_id in kg_ids for item in hpps),
            "on_map": _layer_count("hpp"),
        },
        "map": {
            name: _layer_count(name)
            for name in ("station", "hpp", "reservoir", "lake", "river", "other")
        },
        "spatial": {
            "active_physical_geometries": len(active_physical),
            "eo_ready_entities": len(eo_ready),
            "eo_artifacts": len(eo_artifacts),
        },
        "dwh": dwh,
        "graph": {
            "domain_entity_ids": len(kg_ids),
            "semantic_triples": sum(1 for _ in semantic.splitlines() if _.strip()),
            "provenance_triples": sum(
                1 for line in provenance_path.open(encoding="utf-8") if line.strip()
            ) if provenance_path.is_file() else 0,
        },
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
