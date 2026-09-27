"""Replay all permitted bounded Overpass snapshots and report target coverage."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(ROOT / "scripts"), str(PARSER_ROOT), str(ROOT)]

from import_osm_eo_geometries import SOURCE_NAME, TARGETS, run
from src.storage.catalog import AssetCatalog


def main() -> int:
    assets = sorted(AssetCatalog().find_by_source(SOURCE_NAME), key=lambda item: item.retrieved_at)
    snapshots = []
    union = set()
    for asset in assets:
        try:
            result = run(apply=False, buffer_m=500.0, segment_radius_m=9000.0, asset_id=asset.asset_id)
            names = {str(row["name"]) for row in result["published"]}
            union.update(names)
            snapshots.append({"asset_id": asset.asset_id, "endpoint": asset.source_url,
                              "retrieved_at": asset.retrieved_at.isoformat(), "status": "SUCCESS",
                              "source_elements": result["source_elements"], "matched_targets": len(result["published"]),
                              "missing_targets": result["missing"]})
        except Exception as exc:
            snapshots.append({"asset_id": asset.asset_id, "endpoint": asset.source_url,
                              "retrieved_at": asset.retrieved_at.isoformat(), "status": "FAILED",
                              "error": f"{type(exc).__name__}: {exc}"})
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "contract": "curated named hydro targets; not an exhaustive OSM dump",
        "requested_targets": len(TARGETS),
        "snapshots_requested": len(assets),
        "snapshots_success": sum(row["status"] == "SUCCESS" for row in snapshots),
        "snapshots_failed": sum(row["status"] == "FAILED" for row in snapshots),
        "retried_endpoints": sorted({str(asset.source_url) for asset in assets}),
        "union_canonical_matches": len(union),
        "snapshots": snapshots,
    }
    output = PARSER_ROOT / "storage/orchestration/audit/osm_snapshot_coverage.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
