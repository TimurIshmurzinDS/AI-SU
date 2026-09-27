"""Close the local Global Hydropower Tracker snapshot without live access."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from shapely.geometry import Point, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT))

from src.storage.catalog import AssetCatalog

OUT = ROOT / "storage/orchestration/audit/gem_snapshot_closure.json"
BOUNDARY = WORKSPACE / "qgis/data/generated/basin_boundary.geojson"


def main() -> int:
    candidates = [asset for asset in AssetCatalog().iter_assets()
                  if str(asset.original_filename).casefold() == "hydropower.xlsx"
                  and asset.stored_path and Path(asset.stored_path).is_file()]
    if not candidates:
        raise RuntimeError("LOCAL_GEM_HYDROPOWER_SNAPSHOT_MISSING")
    asset = max(candidates, key=lambda item: item.retrieved_at)
    frame = pd.read_excel(Path(asset.stored_path), sheet_name="Data")
    kazakhstan = frame[
        frame["Country/Area 1"].eq("Kazakhstan") | frame["Country/Area 2"].eq("Kazakhstan")
    ].copy()
    boundary_doc = json.loads(BOUNDARY.read_text(encoding="utf-8"))
    boundary = unary_union([shape(feature["geometry"]) for feature in boundary_doc.get("features", [])])
    entity_by_gem = {}
    for line in (ROOT / "storage/canonical/entities.jsonl").open(encoding="utf-8"):
        entity = json.loads(line)
        gem_id = (entity.get("metadata") or {}).get("gem_location_id")
        if gem_id:
            entity_by_gem[str(gem_id)] = entity
    records = []
    for _, row in kazakhstan.iterrows():
        point = Point(float(row["Longitude"]), float(row["Latitude"]))
        gem_id = str(row["GEM location ID"])
        entity = entity_by_gem.get(gem_id)
        spatial_basin = bool(point.intersects(boundary))
        records.append({
            "gem_location_id": gem_id,
            "gem_unit_id": str(row["GEM unit ID"]),
            "name": str(row["Project Name"]),
            "capacity_mw": float(row["Capacity (MW)"]),
            "status": str(row["Status"]),
            "river": None if pd.isna(row["River / Watercourse"]) else str(row["River / Watercourse"]),
            "latitude": float(row["Latitude"]),
            "longitude": float(row["Longitude"]),
            "spatial_basin_intersection": spatial_basin,
            "canonical_entity_id": entity.get("entity_id") if entity else None,
            "canonical_scope": (entity.get("metadata") or {}).get("scope_status") if entity else None,
            "classification": "BASIN_ENTITY_LINKED" if spatial_basin and entity else
                              "UNRESOLVED_SCOPE" if spatial_basin else "OUT_OF_SCOPE",
        })
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "live_source_status": "BLOCKED_CAPABILITY_TOKEN_AND_LICENSE_FORM",
        "snapshot_asset_id": asset.asset_id,
        "snapshot_sha256": asset.sha256 or hashlib.sha256(Path(asset.stored_path).read_bytes()).hexdigest(),
        "snapshot_rows_global": len(frame),
        "kazakhstan_records": len(records),
        "basin_records": sum(row["classification"] == "BASIN_ENTITY_LINKED" for row in records),
        "out_of_basin_records": sum(row["classification"] == "OUT_OF_SCOPE" for row in records),
        "unresolved_records": sum(row["classification"] == "UNRESOLVED_SCOPE" for row in records),
        "canonical_matches": sum(bool(row["canonical_entity_id"]) for row in records),
        "records": records,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "records"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
