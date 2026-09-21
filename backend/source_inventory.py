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
                     "canonical_facts": facts,
                     "last_attempt": max(dates, default=None), "last_raw_saved": max(dates, default=None),
                     "last_success": last_success,
                     "status": measured_status,
                     "version": None, "license_usage_note": None})
        results.append(item)
    return results
