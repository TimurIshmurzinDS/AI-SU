"""Persist and validate the section 7.1 source-by-source completion contract."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.source_inventory import source_inventory


ACCEPTED = {
    "READY", "READY_WITH_BLOCKERS", "READY_BOUNDED", "REFERENCE_READY",
    "BLOCKED", "EXCLUDED",
}


def build() -> dict:
    sources = source_inventory()
    unresolved = [
        source["source_id"] for source in sources
        if source.get("status") not in ACCEPTED
    ]
    audit_root = PROJECT_ROOT / "AI-For-Energy-parser/storage/orchestration"
    basin_audit_path = audit_root / "basin_coverage/latest.json"
    gap_audit_path = audit_root / "gap_matrix/latest.json"
    basin_audit = json.loads(basin_audit_path.read_text(encoding="utf-8")) if basin_audit_path.is_file() else {}
    gap_audit = json.loads(gap_audit_path.read_text(encoding="utf-8")) if gap_audit_path.is_file() else {}
    detailed_audit_root = audit_root / "audit"
    kaz_inventory_path = detailed_audit_root / "kazhydromet_2024_asset_inventory.json"
    eo_coverage_path = detailed_audit_root / "eo_coverage.json"
    station_closure_path = detailed_audit_root / "station_closure_matrix.json"
    hpp_closure_path = detailed_audit_root / "station_hpp_coverage.json"
    scope_closure_path = detailed_audit_root / "unresolved_scope_classification.json"
    water_quality_path = detailed_audit_root / "water_quality_projection.json"
    spatial_path = detailed_audit_root / "spatial_exactness.json"
    kaz_inventory = json.loads(kaz_inventory_path.read_text(encoding="utf-8")) if kaz_inventory_path.is_file() else {}
    eo_coverage = json.loads(eo_coverage_path.read_text(encoding="utf-8")) if eo_coverage_path.is_file() else {}
    station_closure = json.loads(station_closure_path.read_text(encoding="utf-8")) if station_closure_path.is_file() else {}
    hpp_closure = json.loads(hpp_closure_path.read_text(encoding="utf-8")) if hpp_closure_path.is_file() else {}
    scope_closure = json.loads(scope_closure_path.read_text(encoding="utf-8")) if scope_closure_path.is_file() else {}
    water_quality = json.loads(water_quality_path.read_text(encoding="utf-8")) if water_quality_path.is_file() else {}
    spatial = json.loads(spatial_path.read_text(encoding="utf-8")) if spatial_path.is_file() else {}
    unresolved_scope_records = sum(
        int((source.get("scope_breakdown") or {}).get("UNRESOLVED_SCOPE") or 0)
        for source in sources
    )
    hpp_records = (hpp_closure.get("hpp") or {}).get("records") or []
    hpp_missing_without_reason = sum(
        1 for row in hpp_records
        for field, present_key in {
            "coordinates": "has_coordinates", "capacity": "has_capacity", "river": "has_river",
            "reservoir": "has_reservoir", "owner": "has_owner", "operator": "has_operator",
            "generation_2024_plus": "has_generation_2024_plus", "tariff": "has_tariff",
            "workforce": "has_workforce", "commissioning": "has_commissioning", "region": "has_region",
        }.items()
        if not row.get(present_key) and not (row.get("blockers") or {}).get(field)
    )
    scope_reasons = (scope_closure.get("plan") or {}).get("remaining_reasons") or {}
    scope_reasoned = sum(int(value) for value in scope_reasons.values())
    wq_accounted = (
        int(water_quality.get("accepted_candidate_rows") or 0)
        + sum(int(value) for value in (water_quality.get("rejected") or {}).values())
    )
    spatial_subsets = spatial.get("subsets") or []
    eo_rows = eo_coverage.get("entities") or []
    closure_checks = {
        "station_material_open_gaps": int((station_closure.get("summary") or {}).get("material_open_gaps") or 0),
        "hpp_missing_fields_without_reason": hpp_missing_without_reason,
        "scope_unresolved_without_reason": max(0, unresolved_scope_records - scope_reasoned),
        "water_quality_candidate_accounting_gap": max(
            0, int(water_quality.get("explicit_summary_candidates") or 0) - wq_accounted
        ),
        "water_quality_validated_projection_missing": 0 if int(water_quality.get("loaded_unique_summary_facts") or 0) > 0 else 1,
        "spatial_invalid_or_bbox_only_subsets": sum(
            not row.get("all_intersect_boundary")
            or int(row.get("valid_geometries") or 0) != int(row.get("exact_intersections") or 0)
            for row in spatial_subsets
        ),
        "eo_entities_without_result_or_blocker": sum(
            not row.get("reference_validated") and not row.get("blocker") for row in eo_rows
        ),
    }
    terminal_blockers = {
        "stations_no_source_coordinates": int(
            ((station_closure.get("summary") or {}).get("coordinate_closure_statuses") or {}).get("NO_SOURCE_COORDINATES") or 0
        ),
        "stations_no_published_observations": int((station_closure.get("summary") or {}).get("terminal_observation_blockers") or 0),
        "kazhydromet_partial_water_quality_assets_bounded": int(
            (kaz_inventory.get("category_counts") or {}).get("PARTIALLY_PARSED") or 0
        ),
        "scope_jambyl_without_allowed_district": scope_reasoned,
        "eo_reference_validated_entities": int((eo_coverage.get("summary") or {}).get("reference_validated_entities") or 0),
        "eo_blockers": (eo_coverage.get("summary") or {}).get("blockers") or {},
    }
    evidence_layer_closed = bool(sources and spatial_subsets and eo_rows) and all(
        int(value) == 0 for value in closure_checks.values()
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin — Kazakhstan",
        "acceptance_statuses": sorted(ACCEPTED),
        "acceptance_passed": not unresolved,
        "acceptance_meaning": "source registry status contract only; not evidence-layer closure",
        "evidence_layer_closed": evidence_layer_closed,
        "final_snapshot_allowed": evidence_layer_closed,
        "closure_checks": closure_checks,
        "terminal_blockers": terminal_blockers,
        "unresolved_sources": unresolved,
        "sources": sources,
    }
    output = PROJECT_ROOT / "AI-For-Energy-parser/storage/orchestration/source_closure/source_matrix.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    result = build()
    print(json.dumps({
        "acceptance_passed": result["acceptance_passed"],
        "evidence_layer_closed": result["evidence_layer_closed"],
        "final_snapshot_allowed": result["final_snapshot_allowed"],
        "closure_checks": result["closure_checks"],
        "terminal_blockers": result["terminal_blockers"],
        "unresolved_sources": result["unresolved_sources"],
        "statuses": {source["source_id"]: source["status"] for source in result["sources"]},
    }, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["acceptance_passed"] else 1)
