"""Extract exact OSM river relations from the local named-hydrography snapshot.

Outputs are reference line geometry, not waterbody boundaries, canonical
identity decisions, operational AOIs, or scientific measurements.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path


RELATIONS = {
    "ESENTAI": "relation/3953832",
    "URAL": "relation/214415",
    "SYR_DARYA": "relation/1206456",
}
DEFAULT_SOURCE = Path(__file__).resolve().parents[1] / "backend" / "resources" / "kazakhstan-osm-named-hydrography.geojson"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "release" / "national-open-water-reference-extract-20261027"


def select_relations(collection: dict, relation_ids: list[str]) -> list[dict]:
    if (not isinstance(collection, dict) or collection.get("type") != "FeatureCollection"
            or not isinstance(collection.get("features"), list)):
        raise ValueError("OSM_FEATURE_COLLECTION_INVALID")
    if (not isinstance(relation_ids, list) or not relation_ids
            or any(not isinstance(item, str) or not item.startswith("relation/") for item in relation_ids)
            or len(set(relation_ids)) != len(relation_ids)):
        raise ValueError("OSM_RELATION_IDS_INVALID")
    by_id = {}
    wanted = set(relation_ids)
    for feature in collection["features"]:
        if not isinstance(feature, dict):
            continue
        properties = feature.get("properties") or {}
        ref = feature.get("id") or properties.get("osm_ref")
        if ref not in wanted:
            continue
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates")
        if (ref in by_id or geometry.get("type") != "MultiLineString"
                or not isinstance(coordinates, list) or not coordinates
                or any(not isinstance(line, list) or len(line) < 2 for line in coordinates)):
            raise ValueError("OSM_RELATION_NOT_UNIQUE")
        by_id[ref] = deepcopy(feature)
    if set(by_id) != wanted:
        raise ValueError("OSM_RELATION_NOT_UNIQUE")
    return [by_id[item] for item in relation_ids]


def extract(source_path: Path, output_dir: Path) -> dict:
    source_path, output_dir = Path(source_path), Path(output_dir)
    raw = source_path.read_bytes()
    source_sha256 = hashlib.sha256(raw).hexdigest()
    source = json.loads(raw)
    selected = select_relations(source, list(RELATIONS.values()))
    output_dir.mkdir(parents=True, exist_ok=False)
    artifacts = []
    for (name, osm_ref), feature in zip(RELATIONS.items(), selected, strict=True):
        document = {
            "type": "FeatureCollection",
            "metadata": {
                "source_snapshot": source_path.name,
                "source_snapshot_sha256": source_sha256,
                "osm_ref": osm_ref,
                "source_url": f"https://www.openstreetmap.org/{osm_ref}",
                "geometry_semantics": "NAMED_OSM_WATERWAY_REFERENCE_LINE",
                "review_status": "REFERENCE_ONLY_IDENTITY_AND_COMPLETENESS_UNCONFIRMED",
                "complete_reference_geometry": False,
            },
            "features": [feature],
        }
        payload = (json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        filename = f"{name.lower()}-reference.geojson"
        (output_dir / filename).write_bytes(payload)
        artifacts.append({"name": name, "osm_ref": osm_ref, "path": filename,
                          "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)})
    manifest = {
        "schema": "ai-su-national-osm-reference-extract/v1",
        "source_snapshot": source_path.name,
        "source_snapshot_sha256": source_sha256,
        "source_feature_count": len(source["features"]),
        "extracted_relation_count": len(artifacts),
        "artifacts": artifacts,
        "limitations": [
            "OSM waterway relations are reference linework, not water-surface polygons or measured widths.",
            "Relation identity, completeness, and canonical database bindings remain unreviewed.",
            "No AOI was registered and no satellite processing was started.",
        ],
        "processing_jobs_started": 0,
        "scientific_validation": "COMPUTED_UNVALIDATED",
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    (output_dir / "manifest.json").write_bytes(manifest_bytes)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = extract(args.source, args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
