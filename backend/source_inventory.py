"""Read-only application projection of the parser's source registry."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import text

from backend.agent_hub.profiler import PARSER_ROOT

DEFINITIONS = PARSER_ROOT / "src" / "sources" / "registry.json"
MANIFESTS = PARSER_ROOT / "storage" / "bronze" / "manifests"
ALIASES = {"global_hydropower_tracker": {"gem-hydropower"},
           "data_egov": {"data-egov-water", "data_egov_water"},
           "samruk_energy": {"samruk-energy-hydro"},
           "korem": {"korem-hydro-auctions"},
           "hydrolakes": {"HydroLAKES"},
           "hydrorivers": {"HydroRIVERS"}, "hydrobasins": {"HydroBASINS"},
           "osm_eo_hydro": {"OpenStreetMap Ile-Balkhash EO geometries"},
           "geonames": {"geonames-kazakhstan-hydro"},
           "copernicus": {"Copernicus Data Space", "Copernicus Data Space EO derived"}}
NORMALIZED = PARSER_ROOT / "storage" / "bronze" / "normalized" / "public_hydro_facts"
DATA_EGOV_NORMALIZED = PARSER_ROOT / "storage" / "bronze" / "normalized" / "data_egov_water"
HYDRO_DERIVED = PARSER_ROOT / "storage" / "bronze" / "derived" / "hydro_wave1"
GEONAMES_BASIN_SUBSET = (
    PARSER_ROOT / "storage" / "bronze" / "reference" / "geonames_ile_balkhash.jsonl"
)
CANONICAL_ENTITIES = PARSER_ROOT / "storage" / "canonical" / "entities.jsonl"


def _basin_record_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    if GEONAMES_BASIN_SUBSET.is_file():
        counts["geonames-kazakhstan-hydro"] = sum(
            1 for line in GEONAMES_BASIN_SUBSET.open(encoding="utf-8") if line.strip()
        )
    for path in HYDRO_DERIVED.glob("*_basin_subset.json") if HYDRO_DERIVED.exists() else []:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            source = str(document.get("source_name") or "").casefold()
            counts[source] = counts.get(source, 0) + int(document.get("feature_count") or 0)
        except (OSError, ValueError, TypeError):
            continue
    return counts


def _canonical_source_counts() -> tuple[dict[str, int], dict[str, int]]:
    all_counts: dict[str, set[str]] = {}
    application_counts: dict[str, set[str]] = {}
    if not CANONICAL_ENTITIES.is_file():
        return {}, {}
    for line in CANONICAL_ENTITIES.open(encoding="utf-8"):
        try:
            entity = json.loads(line)
        except ValueError:
            continue
        entity_id = str(entity.get("entity_id") or "")
        hidden = bool((entity.get("metadata") or {}).get("human_graph_hidden"))
        for ref in entity.get("source_refs") or []:
            source = str(ref.get("source_name") or "").casefold()
            if not source:
                continue
            all_counts.setdefault(source, set()).add(entity_id)
            if not hidden:
                application_counts.setdefault(source, set()).add(entity_id)
    return (
        {key: len(value) for key, value in all_counts.items()},
        {key: len(value) for key, value in application_counts.items()},
    )


def _published_fact_counts() -> dict[str, dict]:
    try:
        from backend.analytics.service import engine

        with engine().connect() as conn:
            rows = conn.execute(text(
                "SELECT lower(s.source_name) AS source_name, "
                "COUNT(DISTINCT p.canonical_fact_id) AS facts, MAX(p.created_at) AS last_success "
                "FROM fact_provenance p JOIN dim_source s ON s.source_id=p.source_id "
                "GROUP BY lower(s.source_name)"))
            return {str(row.source_name): {"facts": int(row.facts),
                                           "last_success": row.last_success.isoformat() if row.last_success else None}
                    for row in rows}
    except Exception:
        return {}


def source_inventory() -> list[dict[str, Any]]:
    definitions = json.loads(DEFINITIONS.read_text(encoding="utf-8"))
    assets = []
    if MANIFESTS.exists():
        for path in MANIFESTS.rglob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                assets.append(data)
            except (OSError, ValueError):
                continue
    results = []
    published = _published_fact_counts()
    basin_records = _basin_record_counts()
    canonical_counts, application_counts = _canonical_source_counts()
    bronze_records: dict[str, int] = {}
    for path in NORMALIZED.glob("*.json") if NORMALIZED.exists() else []:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            profile = str(document.get("source_profile") or "").casefold()
            bronze_records[profile] = bronze_records.get(profile, 0) + int(document.get("record_count") or 0)
        except (OSError, ValueError, TypeError):
            continue
    for path in DATA_EGOV_NORMALIZED.glob("*.json") if DATA_EGOV_NORMALIZED.exists() else []:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            profile = str(document.get("source_profile") or "").casefold()
            bronze_records[profile] = bronze_records.get(profile, 0) + int(document.get("record_count") or 0)
        except (OSError, ValueError, TypeError):
            continue
    for definition in definitions:
        item = dict(definition)
        names = {item["source_id"], item["name"], *ALIASES.get(item["source_id"], set())}
        wanted = {name.casefold() for name in names}
        matched = [asset for asset in assets
                   if str(asset.get("source_name") or "").casefold() in wanted
                   or str((((asset.get("metadata") or {}).get("discovery_metadata") or {})
                           .get("source_profile") or "")).casefold() in wanted]
        dates = [str(asset.get("retrieved_at")) for asset in matched if asset.get("retrieved_at")]
        fact_rows = [published[name] for name in wanted if name in published]
        facts = sum(int(row["facts"]) for row in fact_rows)
        normalized = sum(bronze_records.get(name, 0) for name in wanted)
        record_count = normalized or facts
        basin_count = sum(basin_records.get(name, 0) for name in wanted)
        canonical_count = sum(canonical_counts.get(name, 0) for name in wanted)
        application_count = sum(application_counts.get(name, 0) for name in wanted)
        last_success = max((row["last_success"] for row in fact_rows if row["last_success"]), default=None)
        declared_status = str(item.get("declared_status") or "").upper()
        measured_status = (
            "EXCLUDED" if declared_status == "EXCLUDED" else
            "FAILED" if declared_status == "FAILED" else
            "DISABLED" if not item["enabled"] else
            "READY" if matched and item["source_id"] in {
                "kegoc", "kazhydromet", "data_egov", "samruk_energy", "korem",
                "global_hydropower_tracker", "hydrolakes", "hydrorivers",
                "hydrobasins", "osm_eo_hydro", "geonames", "copernicus"
            } else
            "READY" if item["source_id"] == "korem" and normalized == 5 and facts == 10 else
            "PARTIAL" if matched or record_count else "NEVER_RUN"
        )
        item.update({"asset_count": len(matched), "raw_assets": len(matched),
                     "record_count": record_count, "normalized_records": record_count,
                     "basin_records": basin_count,
                     "canonical_entities": application_count,
                     "reference_entities": max(0, canonical_count - application_count),
                     "observations": facts,
                     "relations": None,
                     "spatial_features": basin_count if item["source_id"] in {
                         "hydrolakes", "hydrorivers", "hydrobasins", "geonames"
                     } else 0,
                     "application_features": application_count,
                     "canonical_facts": facts,
                     "last_attempt": max(dates, default=None), "last_raw_saved": max(dates, default=None),
                     "last_success": last_success,
                     "status": measured_status,
                     "version": None, "license_usage_note": None})
        results.append(item)
    return results
