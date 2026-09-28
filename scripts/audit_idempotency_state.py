"""Capture and compare the persistent counters used by the rebuild idempotency gate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.analytics.service import engine

PARSER = ROOT / "AI-For-Energy-parser"


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def collect() -> dict[str, int]:
    queries = {
        "observations": "SELECT COUNT(*) FROM fact_observation",
        "water_quality_summaries": "SELECT COUNT(*) FROM fact_water_quality_summary",
        "water_quality_provenance": "SELECT COUNT(*) FROM fact_water_quality_provenance",
        "canonical_entities_dwh": "SELECT COUNT(*) FROM dim_entity",
        "scope_entities": "SELECT COUNT(*) FROM bridge_hydro_scope_entity",
        "energy_relations": "SELECT COUNT(*) FROM bridge_energy_relation",
        "documents": "SELECT COUNT(*) FROM dim_document",
    }
    with engine().connect() as connection:
        result = {name: int(connection.execute(text(query)).scalar() or 0) for name, query in queries.items()}
    result["canonical_entities_file"] = sum(
        1 for line in (PARSER / "storage/canonical/entities.jsonl").open(encoding="utf-8") if line.strip()
    )
    result["canonical_relations_file"] = sum(
        1 for line in (PARSER / "storage/canonical/semantic/relations.jsonl").open(encoding="utf-8") if line.strip()
    )
    result["semantic_triples"] = sum(
        1 for line in (PARSER / "storage/graph/export/semantic.nt").open(encoding="utf-8") if line.strip()
    )
    result["provenance_triples"] = sum(
        1 for line in (PARSER / "storage/graph/export/provenance.nt").open(encoding="utf-8") if line.strip()
    )
    result["spatial_versions"] = len(list((PARSER / "storage/bronze/spatial_representations").glob("*.json")))
    manifests = set()
    for path in (PARSER / "storage/bronze/manifests").rglob("*.json"):
        try:
            asset_id = _json(path).get("asset_id")
            if asset_id:
                manifests.add(str(asset_id))
        except (OSError, ValueError):
            continue
    result["raw_unique_assets"] = len(manifests)
    for category in ("hpp", "station", "reservoir", "river", "river_point", "lake", "semantic_relation_links"):
        result[f"gis_{category}"] = len((_json(ROOT / f"qgis/data/generated/{category}.geojson").get("features") or []))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    current = collect()
    payload: dict = {"counts": current}
    exit_code = 0
    if args.compare:
        before = _json(args.compare).get("counts") or {}
        deltas = {key: current.get(key, 0) - int(before.get(key, 0)) for key in sorted(set(before) | set(current))}
        payload.update({"before": before, "deltas": deltas, "idempotent": all(value == 0 for value in deltas.values())})
        exit_code = 0 if payload["idempotent"] else 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
