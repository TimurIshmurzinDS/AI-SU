"""Verify exact-basin HydroSHEDS subsets and their geometry integrity."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pyogrio
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.hydrography.hydrosheds_ingest import DEFAULT_BASIN_BOUNDARY

DERIVED = ROOT / "storage/bronze/derived/hydro_wave1"
OUT = ROOT / "storage/orchestration/audit"


def _checksum(frame, id_field: str) -> str:
    digest = hashlib.sha256()
    for _, row in frame.sort_values(id_field).iterrows():
        digest.update(str(row[id_field]).encode("utf-8"))
        digest.update(row.geometry.wkb)
    return digest.hexdigest()


def build() -> dict:
    boundary_doc = json.loads(DEFAULT_BASIN_BOUNDARY.read_text(encoding="utf-8"))
    boundary = unary_union([shape(feature["geometry"]) for feature in boundary_doc.get("features", [])])
    boundary_checksum = hashlib.sha256(DEFAULT_BASIN_BOUNDARY.read_bytes()).hexdigest()
    subsets = []
    totals = {}
    for manifest_path in sorted(DERIVED.glob("*_basin_subset.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        geojson = manifest_path.with_suffix(".geojson")
        frame = pyogrio.read_dataframe(geojson)
        id_field = str(manifest["feature_id_field"])
        exact_hits = int(frame.geometry.intersects(boundary).sum())
        record = {
            "source": manifest.get("source_name"),
            "source_asset_id": manifest.get("source_asset_id"),
            "level": manifest.get("hydrobasins_level"),
            "raw_archive_checksum": manifest.get("source_sha256"),
            "bbox_candidates": int(manifest.get("feature_count_before_basin_filter") or 0),
            "exact_intersections": len(frame),
            "all_intersect_boundary": exact_hits == len(frame),
            "valid_geometries": int(frame.geometry.is_valid.sum()),
            "empty_geometries": int(frame.geometry.is_empty.sum()),
            "unique_source_ids": int(frame[id_field].nunique()),
            "geometry_checksum": _checksum(frame, id_field),
            "scope_status": manifest.get("scope_status"),
            "spatial_predicate": manifest.get("spatial_predicate"),
        }
        subsets.append(record)
        totals[str(record["source"])] = totals.get(str(record["source"]), 0) + len(frame)
    resolution_path = ROOT / "storage/orchestration/source_closure/hydrolakes_resolution.json"
    resolution = json.loads(resolution_path.read_text(encoding="utf-8")) if resolution_path.is_file() else {}
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "authoritative_boundary": {
            "path": str(DEFAULT_BASIN_BOUNDARY.resolve()),
            "sha256": boundary_checksum,
            "valid": boundary.is_valid,
            "empty": boundary.is_empty,
            "crs": "EPSG:4326",
        },
        "totals": totals,
        "subsets": subsets,
        "hydrolakes_resolution": {
            "canonical_matches": resolution.get("canonical_matches"),
            "named_features": resolution.get("named_features"),
            "unmatched_reference_polygons": resolution.get("unnamed_reference_features"),
            "application_publication_policy": "matched named canonical entities only; remaining polygons reference layer",
        },
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = build()
    (OUT / "spatial_exactness.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Exact-basin spatial audit", "", "```json", json.dumps(payload, ensure_ascii=False, indent=2), "```", ""]
    (OUT / "spatial_exactness.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
