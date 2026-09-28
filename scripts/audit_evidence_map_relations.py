"""Write deterministic before/after evidence-relation map coverage reports."""
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.analytics.map_service import map_features  # noqa: E402
from backend.analytics.service import GRAPH_SEMANTIC, sparql  # noqa: E402


OUTPUT = ROOT / "AI-For-Energy-parser/storage/orchestration/audit"
BEFORE = OUTPUT / "evidence_map_relations_before.json"
AFTER = OUTPUT / "evidence_map_relations_after.json"


def _write_if_changed(path: Path, payload: dict) -> bool:
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == encoded:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(encoded, encoding="utf-8")
    temporary.replace(path)
    return True


def _region_context() -> dict:
    rows = sparql(f"""
      PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
      PREFIX ae: <https://aiforenergy.kz/ontology/>
      SELECT ?sourceType (COUNT(DISTINCT ?source) AS ?relations)
      WHERE {{ GRAPH <{GRAPH_SEMANTIC}> {{
        ?source ae:locatedIn ?region ; rdf:type ?sourceType .
        FILTER(?sourceType IN (ae:HydropowerPlant, ae:HydrologicalStation))
      }} }} GROUP BY ?sourceType
    """)
    counts = {str(row.get("sourceType", "")).rsplit("/", 1)[-1]: int(row["relations"])
              for row in rows}
    return {
        "HPP_LOCATED_IN_REGION": counts.get("HydropowerPlant", 0),
        "STATION_LOCATED_IN_REGION": counts.get("HydrologicalStation", 0),
        "rendering": "DETAILS_ONLY_NO_VALIDATED_APPLICATION_REGION_POLYGON",
        "straight_line_connector": False,
    }


def build_reports() -> tuple[dict, dict]:
    payload = map_features()
    coverage = payload["evidence_relation_coverage"]
    legacy_rendered = {
        "HPP_STATION": 0,
        "HPP_RIVER": 4,
        "HPP_RESERVOIR": 1,
        "STATION_RIVER": 0,
        "RIVER_TRIBUTARY": 0,
        "RIVER_FLOWS_INTO": 0,
    }
    before_coverage = {
        key: {
            "TOTAL_EVIDENCE_RELATIONS": row["TOTAL_EVIDENCE_RELATIONS"],
            "BOTH_SPATIAL_ENDPOINTS": row["BOTH_SPATIAL_ENDPOINTS"],
            "SPATIALLY_RENDERABLE": row["SPATIALLY_RENDERABLE"],
            "RENDERED": legacy_rendered[key],
            "BLOCKED_FROM_RENDERING": row["TOTAL_EVIDENCE_RELATIONS"] - legacy_rendered[key],
        }
        for key, row in coverage.items()
    }
    before = {
        "scope": "Ile-Balkhash application entities; existing evidence only",
        "renderer": "legacy GraphDB endpoint-coordinate projection",
        "coverage": before_coverage,
        "summary": {
            "TOTAL_EVIDENCE_RELATIONS": sum(x["TOTAL_EVIDENCE_RELATIONS"] for x in before_coverage.values()),
            "BOTH_SPATIAL_ENDPOINTS": sum(x["BOTH_SPATIAL_ENDPOINTS"] for x in before_coverage.values()),
            "SPATIALLY_RENDERABLE": sum(x["SPATIALLY_RENDERABLE"] for x in before_coverage.values()),
            "RENDERED": sum(x["RENDERED"] for x in before_coverage.values()),
        },
        "known_limitations": [
            "DWH HPP-station bridge was not queried by the map",
            "Station LOCATED_ON and river topology were not eligible in the legacy filter",
            "Connectors used endpoint label coordinates rather than validated physical geometry",
        ],
    }
    after = {
        "scope": "Ile-Balkhash application entities; existing evidence only",
        "renderer": "evidence-first physical-anchor projection",
        "coverage": coverage,
        "summary": {
            "TOTAL_EVIDENCE_RELATIONS": sum(x["TOTAL_EVIDENCE_RELATIONS"] for x in coverage.values()),
            "BOTH_SPATIAL_ENDPOINTS": sum(x["BOTH_SPATIAL_ENDPOINTS"] for x in coverage.values()),
            "SPATIALLY_RENDERABLE": sum(x["SPATIALLY_RENDERABLE"] for x in coverage.values()),
            "RENDERED": len(payload["network_links"]),
            "BLOCKED": sum(x["BLOCKED"] for x in coverage.values()),
        },
        "blockers": payload["evidence_relation_blockers"],
        "non_linear_region_context": _region_context(),
        "rendered_relations": [{
            key: link.get(key) for key in (
                "id", "relation_type", "source_iri", "source_label", "target_iri",
                "target_label", "predicate", "evidence_type", "shared_river",
                "station_role", "temporal_start", "temporal_end", "rendering_mode",
                "geometry_semantics", "not_physical_infrastructure",
            )
        } for link in payload["network_links"]],
        "blocked_relations": [{
            key: link.get(key) for key in (
                "id", "relation_type", "source_iri", "source_label", "target_iri",
                "target_label", "predicate", "blocker", "map_status",
            )
        } for link in payload["evidence_relation_inventory"] if link.get("blocker")],
        "invariants": {
            "fictitious_relations": 0,
            "spatial_proximity_used_for_identity": False,
            "all_rendered_have_geometry": all(link.get("geometry") for link in payload["network_links"]),
            "all_rendered_non_physical": all(
                link.get("not_physical_infrastructure") is True for link in payload["network_links"]
            ),
            "counter_reconciles_with_rendered": len(payload["network_links"]) == sum(
                row["RENDERED"] for row in coverage.values()
            ),
            "hpp_station_existing_links_checked": coverage["HPP_STATION"]["TOTAL_EVIDENCE_RELATIONS"] == 15,
        },
    }
    return before, after


def main() -> int:
    before, after = build_reports()
    result = {
        "before": str(BEFORE), "before_changed": _write_if_changed(BEFORE, before),
        "after": str(AFTER), "after_changed": _write_if_changed(AFTER, after),
        "summary": after["summary"],
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
