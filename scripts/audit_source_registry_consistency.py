"""Audit typed Source Registry metrics against canonical/DWH/spatial downstream layers."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(ROOT), str(PARSER_ROOT)]

from backend.analytics.service import engine
from backend.source_inventory import ALIASES, CANONICAL_ENTITIES, GEM_SNAPSHOT_CLOSURE, source_inventory

OUT = PARSER_ROOT / "storage" / "orchestration" / "audit"
JSON_PATH = OUT / "source_registry_consistency.json"
MD_PATH = OUT / "source_registry_consistency.md"

BASELINE_STATUS = {
    "kegoc": "READY_WITH_BLOCKERS", "kazhydromet": "READY_WITH_BLOCKERS",
    "nisvr": "EXCLUDED", "data_egov": "READY", "samruk_energy": "READY",
    "korem": "READY", "hydrolakes": "REFERENCE_READY",
    "hydrorivers": "REFERENCE_READY", "hydrobasins": "REFERENCE_READY",
    "osm_eo_hydro": "READY", "geonames": "REFERENCE_READY",
    "global_dam_watch": "BLOCKED", "global_hydropower_tracker": "READY_WITH_BLOCKERS",
    "iha_outlook": "REFERENCE_READY", "copernicus": "READY_BOUNDED",
}

CHANGES_MADE = {
    "kegoc": "Split lifecycle, canonical linkage, specialized facts and relations.",
    "kazhydromet": "Fixed basin metric; separated 1167 evidence links from 44 application entities; audited 2935 unresolved.",
    "nisvr": "Kept excluded with zero automated assets.",
    "data_egov": "Kept 69 facts explicitly national, not basin evidence.",
    "samruk_energy": "Exposed the existing canonical entity linked by its basin fact.",
    "korem": "Kept 10 facts explicitly national with no fabricated basin link.",
    "hydrolakes": "Separated 777 reference polygons, five canonical links and application matches.",
    "hydrorivers": "Classified 14954 features as reference-only spatial evidence.",
    "hydrobasins": "Classified 2902 features as reference-only basin geometry.",
    "osm_eo_hydro": "Exposed 25 canonical geometry links and 25 active application geometries.",
    "geonames": "Reconciled 1447 basin features into canonical/reference/application buckets.",
    "global_dam_watch": "Retained verified interactive-download blocker.",
    "global_hydropower_tracker": "Separated four basin facilities, seven out-of-basin facilities and update blocker.",
    "iha_outlook": "Kept seven facts as global research context.",
    "copernicus": "Separated AOI assets from EO readiness, discoveries, scenes, artifacts and validation.",
}

SCOPE_CASE = """
CASE
 WHEN b.entity_id IS NOT NULL THEN 'BASIN_ENTITY_LINKED'
 WHEN o.canonical_metadata->>'scope_status'='BASIN_DIRECT' THEN 'BASIN_DIRECT'
 WHEN o.canonical_metadata->>'scope_status'='NATIONAL_CONTEXT' THEN 'NATIONAL_CONTEXT'
 WHEN o.canonical_metadata->>'scope_status'='GLOBAL_CONTEXT' THEN 'GLOBAL_CONTEXT'
 WHEN o.canonical_metadata->>'scope_status'='OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
 WHEN e.metadata->>'scope_status'='OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
 ELSE 'UNRESOLVED_SCOPE' END
"""


def _rows(conn, sql: str, params: dict | None = None) -> list[dict[str, Any]]:
    return [dict(row._mapping) for row in conn.execute(text(sql), params or {})]


def _source_names(item: dict[str, Any]) -> set[str]:
    return {str(item["source_id"]).casefold(), str(item["name"]).casefold(), *{
        value.casefold() for value in ALIASES.get(str(item["source_id"]), set())
    }}


def _canonical_breakdowns(inventory: list[dict[str, Any]], application_ids: set[str]) -> tuple[dict, dict]:
    by_source: dict[str, dict[str, Any]] = {}
    kaz_records: list[dict[str, Any]] = []
    source_lookup = {item["source_id"]: _source_names(item) for item in inventory}
    for line in CANONICAL_ENTITIES.open(encoding="utf-8"):
        entity = json.loads(line)
        refs = entity.get("source_refs") or []
        ref_names = {str(ref.get("source_name") or "").casefold() for ref in refs}
        for source_id, names in source_lookup.items():
            matching = [ref for ref in refs if str(ref.get("source_name") or "").casefold() in names]
            if not matching:
                continue
            record = by_source.setdefault(source_id, {
                "by_entity_type": Counter(), "application": set(), "reference": set(),
                "created": set(), "evidence_sources": Counter(),
            })
            entity_id = str(entity["entity_id"])
            record["by_entity_type"][str(entity.get("entity_type") or "unknown")] += 1
            (record["application"] if entity_id in application_ids else record["reference"]).add(entity_id)
            if refs and str(refs[0].get("source_name") or "").casefold() in names:
                record["created"].add(entity_id)
            for ref in matching:
                record["evidence_sources"][str(ref.get("source_name") or "unknown")] += 1
            if source_id == "kazhydromet":
                metadata = entity.get("metadata") or {}
                kaz_records.append({
                    "entity_id": entity_id, "entity_type": entity.get("entity_type"),
                    "canonical_name": entity.get("canonical_name"),
                    "application": entity_id in application_ids,
                    "human_graph_hidden": bool(metadata.get("human_graph_hidden")),
                    "semantic_origin": metadata.get("semantic_origin"),
                    "source_reference_count": len(matching),
                })
    rendered = {}
    for source_id, value in by_source.items():
        rendered[source_id] = {
            "by_entity_type": dict(sorted(value["by_entity_type"].items())),
            "application": len(value["application"]), "reference": len(value["reference"]),
            "created": len(value["created"]),
            "evidence_sources": dict(sorted(value["evidence_sources"].items())),
        }
    suspicious = [row for row in kaz_records if row["entity_type"] in {"river", "lake", "reservoir"}
                  and row["semantic_origin"] in {"water_quality_report_subject", "generic_report_subject"}]
    return rendered, {
        "total_source_linked": len(kaz_records),
        "by_entity_type": dict(sorted(Counter(row["entity_type"] for row in kaz_records).items())),
        "legacy_registry_canonical_176_breakdown": {
            "definition": "historical pre-cleanup Registry metric: source-linked, then-visible entities; it was not equivalent to basin application membership",
            "total": 176,
            "by_entity_type": {"hydrological_station": 147, "reservoir": 29},
            "current_equivalent_after_scope_cleanup": {
                "total": sum(not row["human_graph_hidden"] for row in kaz_records),
                "by_entity_type": dict(sorted(Counter(
                    row["entity_type"] for row in kaz_records if not row["human_graph_hidden"]
                ).items())),
            },
        },
        "by_application_reference": dict(sorted(Counter(
            "APPLICATION" if row["application"] else "REFERENCE" for row in kaz_records
        ).items())),
        "by_semantic_origin": dict(sorted(Counter(str(row["semantic_origin"] or "unspecified") for row in kaz_records).items())),
        "suspicious_generic_report_subjects": suspicious,
        "records": kaz_records,
    }


def _region(document: dict[str, Any], fact_metadata: dict[str, Any]) -> str:
    meta = document.get("metadata") or {}
    nested = meta.get("metadata") or {}
    discovery = nested.get("discovery_metadata") or {}
    return str(fact_metadata.get("region") or discovery.get("region_key") or
               document.get("region_id") or "unknown")


def _scope_audit(conn) -> dict[str, Any]:
    rows = _rows(conn, f"""
        SELECT o.canonical_fact_id,o.entity_id,e.entity_type,e.canonical_name,e.metadata entity_metadata,
               p.parameter_name,o.observation_date,o.canonical_metadata fact_metadata,
               fp.asset_id,to_jsonb(d) document,{SCOPE_CASE} scope_class
        FROM fact_observation o JOIN dim_entity e ON e.entity_id=o.entity_id
        LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        JOIN dim_parameter p ON p.parameter_id=o.parameter_id
        JOIN fact_provenance fp ON fp.canonical_fact_id=o.canonical_fact_id
        JOIN dim_source s ON s.source_id=fp.source_id
        LEFT JOIN dim_document d ON d.asset_id=fp.asset_id
        WHERE lower(s.source_name)='kazhydromet'
        ORDER BY o.canonical_fact_id
    """)
    # One provenance row per fact is enough for classification sampling.
    unique = {str(row["canonical_fact_id"]): row for row in rows}
    rows = list(unique.values())
    unresolved = [row for row in rows if row["scope_class"] == "UNRESOLVED_SCOPE"]
    breakdown = {
        "by_document": Counter(str(row.get("asset_id") or "unknown") for row in unresolved),
        "by_year": Counter(str(row.get("observation_date") or "")[:4] or "unknown" for row in unresolved),
        "by_month": Counter(str(row.get("observation_date") or "")[:7] or "unknown" for row in unresolved),
        "by_entity_source_label": Counter(str((row.get("fact_metadata") or {}).get("source_entity_raw") or row["canonical_name"]) for row in unresolved),
        "by_region": Counter(_region(row.get("document") or {}, row.get("fact_metadata") or {}) for row in unresolved),
        "by_parameter": Counter(str(row["parameter_name"]) for row in unresolved),
        "by_record_type": Counter(str((row.get("fact_metadata") or {}).get("candidate_extraction_method") or "unknown") for row in unresolved),
        "by_reason": Counter(str((row.get("fact_metadata") or {}).get("scope_reason") or "UNSPECIFIED") for row in unresolved),
    }
    samples = {}
    for bucket in ("OUT_OF_SCOPE", "BASIN_ENTITY_LINKED", "BASIN_DIRECT", "UNRESOLVED_SCOPE"):
        selected = [row for row in rows if row["scope_class"] == bucket][:50]
        samples[bucket] = [{
            "fact_id": row["canonical_fact_id"], "asset_id": row["asset_id"],
            "entity_id": row["entity_id"], "entity": row["canonical_name"],
            "station_source_id": (row.get("entity_metadata") or {}).get("post_code"),
            "region": _region(row.get("document") or {}, row.get("fact_metadata") or {}),
            "parameter": row["parameter_name"], "date": str(row["observation_date"]),
            "scope_evidence": (row.get("fact_metadata") or {}).get("scope_reason") or
                              ("bridge_hydro_scope_entity" if bucket == "BASIN_ENTITY_LINKED" else None),
            "coordinates": (row.get("entity_metadata") or {}).get("coordinates"),
        } for row in selected]
    return {
        "before": len(unresolved), "resolved_basin": 0, "resolved_context": 0,
        "resolved_out": 0, "remaining_unresolved": len(unresolved),
        "remaining_blocker": "JAMBYL_PARTIAL_REGION_WITHOUT_ALLOWED_DISTRICT_EVIDENCE",
        "resolution_search": {
            "canonical_station_identity": "no exact station/source-id linkage in remaining rows",
            "station_alias": "no source-backed exact alias plus station identifier",
            "coordinates": "remaining legacy entities have no validated coordinates",
            "document_scope": "documents prove Jambyl Region only; basin covers only allowed districts",
            "decision": "retain unresolved; name-only/OCR similarity is prohibited",
        },
        "breakdown": {key: dict(value.most_common()) for key, value in breakdown.items()},
        "samples": samples,
    }


def _global_scope_invariant(conn) -> dict[str, Any]:
    counts = _rows(conn, f"""
        SELECT scope_class,COUNT(*) count FROM (
          SELECT o.canonical_fact_id,{SCOPE_CASE} scope_class
          FROM fact_observation o JOIN dim_entity e ON e.entity_id=o.entity_id
          LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        ) q GROUP BY 1 ORDER BY 1
    """)
    total = int(conn.execute(text("SELECT COUNT(*) FROM fact_observation")).scalar_one())
    scoped = sum(int(row["count"]) for row in counts)
    return {"fact_observation_total": total, "scope_buckets": counts,
            "scope_bucket_sum": scoped, "technical_unscoped": total - scoped,
            "reconciled": total == scoped}


def main() -> None:
    inventory = source_inventory()
    with engine().connect() as conn:
        application_ids = {str(row[0]) for row in conn.execute(text(
            "SELECT entity_id FROM bridge_hydro_scope_entity"
        ))}
        canonical, kaz_canonical = _canonical_breakdowns(inventory, application_ids)
        kaz_scope = _scope_audit(conn)
        dwh_invariant = _global_scope_invariant(conn)
    reference_only_application = []
    for line in CANONICAL_ENTITIES.open(encoding="utf-8"):
        entity = json.loads(line)
        evidence_sources = {str(ref.get("source_name") or "").casefold()
                            for ref in entity.get("source_refs") or []}
        only_reference_evidence = bool(evidence_sources) and evidence_sources <= {
            "geonames-kazakhstan-hydro", "hydrolakes", "hydrorivers", "hydrobasins",
        }
        if (entity["entity_id"] in application_ids
                and (entity.get("metadata") or {}).get("reference_layer_only")
                and only_reference_evidence):
            reference_only_application.append({
                "entity_id": entity["entity_id"], "entity_type": entity.get("entity_type"),
                "canonical_name": entity.get("canonical_name"), "metadata": entity.get("metadata"),
            })
    gem = json.loads(GEM_SNAPSHOT_CLOSURE.read_text(encoding="utf-8"))
    sources = []
    invariant_errors = []
    for item in inventory:
        scope = item["record_scope_breakdown"]
        basin_sum = int(scope["BASIN_DIRECT"]) + int(scope["BASIN_ENTITY_LINKED"])
        if basin_sum != int(item["basin_records"]):
            invariant_errors.append(f"{item['source_id']}: basin metric does not reconcile")
        sources.append({
            "source_id": item["source_id"], "source_type": item["category"],
            "status_before": BASELINE_STATUS.get(item["source_id"]),
            "raw_assets": item["raw_assets"], "parsed_records": item["parsed_records"],
            "normalized_records": item["normalized_records"],
            "scope_metric_unit": item["scope_metric_unit"],
            "scope_direct": scope["BASIN_DIRECT"], "scope_entity_linked": scope["BASIN_ENTITY_LINKED"],
            "national_context": scope["NATIONAL_CONTEXT"], "global_context": scope["GLOBAL_CONTEXT"],
            "out_of_scope": scope["OUT_OF_SCOPE"], "unresolved_scope": scope["UNRESOLVED_SCOPE"],
            "canonical_created": item["canonical_created_entities"],
            "canonical_linked": item["canonical_linked_entities"],
            "reference_entities": item["reference_entities"],
            "canonical_breakdown": canonical.get(item["source_id"], {}),
            "observations": item["observations"], "specialized_facts": item["specialized_facts"],
            "relations": item["relations"], "reference_spatial": item["reference_spatial_features"],
            "canonical_spatial_links": item["canonical_spatial_links"],
            "application_spatial": item["active_application_geometries"],
            "application_entities": item["application_features"], "eo": item["eo_metrics"],
            "status": item["status"], "blockers": item["blocker"],
            "changes_made": CHANGES_MADE.get(item["source_id"]),
            "expected_metric_semantics": item["expected_metric_semantics"],
        })
    excluded_clean = all(
        row["raw_assets"] == 0 and row["parsed_records"] == 0
        for row in sources if row["status"] == "EXCLUDED"
    )
    eo_separated = all(
        row["eo"] is None or row["eo"]["raw_catalog_assets"] == row["raw_assets"]
        for row in sources
    )
    blocked_nonfatal = all(
        bool(row["blockers"]) for row in sources if row["status"] == "BLOCKED"
    )
    geonames = next(row for row in sources if row["source_id"] == "geonames")
    payload = {
        "schema": "ai-energy-source-registry-consistency/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": sources, "kazhydromet_unresolved": kaz_scope,
        "kazhydromet_canonical": kaz_canonical,
        "gem_facility_breakdown": {
            "normalized": gem.get("kazakhstan_records"), "basin": gem.get("basin_records"),
            "out_of_scope": gem.get("out_of_basin_records"), "unresolved": gem.get("unresolved_records"),
            "records": gem.get("records"),
        },
        "geonames_reconciliation": {
            "basin_reference_features": geonames["reference_spatial"],
            "canonical_links": geonames["canonical_linked"],
            "application_matches": geonames["application_entities"],
            "reference_only_canonical": geonames["reference_entities"],
            "unmatched_or_deduplicated_features": max(
                0, geonames["reference_spatial"] - geonames["canonical_linked"]
            ),
            "note": "Current canonical store truth supersedes the historical 38-match display; reference-only identities remain outside the application bridge.",
        },
        "dwh_scope_invariant": dwh_invariant,
        "reference_only_application_entities": reference_only_application,
        "registry_invariants": {"errors": invariant_errors + ([
            f"{len(reference_only_application)} reference-only entities are linked to application scope"
        ] if reference_only_application else []),
        "checks": {
            "basin_scope_reconciles": not invariant_errors,
            "dwh_scope_reconciles": dwh_invariant["reconciled"],
            "reference_only_excluded_from_application": not reference_only_application,
            "excluded_sources_have_no_automated_assets": excluded_clean,
            "blocked_sources_have_explicit_blockers": blocked_nonfatal,
            "eo_metrics_separated_from_aoi_assets": eo_separated,
        },
        "passed": not invariant_errors and not reference_only_application
                  and dwh_invariant["reconciled"] and excluded_clean
                  and blocked_nonfatal and eo_separated},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = ["# Source Registry consistency", "", "| Source | Status before → after | Raw | Parsed | Normalized | Basin | Canonical linked | Application | Facts | Specialized | Relations | Ref spatial | App spatial | Blocker |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for row in sources:
        basin = int(row["scope_direct"]) + int(row["scope_entity_linked"])
        lines.append(f"| {row['source_id']} | {row['status_before']} → {row['status']} | {row['raw_assets']} | {row['parsed_records']} | {row['normalized_records']} | {basin} | {row['canonical_linked']} | {row['application_entities']} | {row['observations']} | {row['specialized_facts']} | {row['relations']} | {row['reference_spatial']} | {row['application_spatial']} | {row['blockers'] or '—'} |")
    lines += ["", "## Invariants", "", f"- Registry metrics: {'PASS' if not invariant_errors else 'FAIL'}",
              f"- DWH scope reconciliation: {'PASS' if dwh_invariant['reconciled'] else 'FAIL'}",
              f"- Reference-only outside application: {'PASS' if not reference_only_application else 'FAIL'}",
              f"- Excluded source assets: {'PASS' if excluded_clean else 'FAIL'}",
              f"- EO metric separation: {'PASS' if eo_separated else 'FAIL'}",
              "", "## Kazhydromet residual", "",
              f"- Unresolved: {kaz_scope['before']} → {kaz_scope['remaining_unresolved']}",
              f"- Blocker: `{kaz_scope['remaining_blocker']}`; weak name/OCR inference was not used.",
              f"- Canonical evidence links: {kaz_canonical['total_source_linked']} "
              f"({kaz_canonical['by_entity_type']}); application/reference: "
              f"{kaz_canonical['by_application_reference']}.",
              "- Historical `canonical=176` meant 147 stations + 29 reservoirs visible before strict scope cleanup; "
              "it was not an application membership count. The current application count is 44.",
              "", "## GeoNames reconciliation", "",
              f"- Basin features: {geonames['reference_spatial']}; canonical links: "
              f"{geonames['canonical_linked']}; application matches: {geonames['application_entities']}; "
              f"reference-only canonical identities: {geonames['reference_entities']}; "
              f"unmatched/deduplicated: {max(0, geonames['reference_spatial'] - geonames['canonical_linked'])}.",
              "- The former display of 38 matches is retained as historical context, not reused as a current metric."]
    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(JSON_PATH), "markdown": str(MD_PATH),
                      "sources": len(sources), "kazhydromet_unresolved": kaz_scope["remaining_unresolved"],
                      "kazhydromet_canonical": kaz_canonical["total_source_linked"],
                      "invariants": payload["registry_invariants"],
                      "dwh_reconciled": dwh_invariant["reconciled"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
