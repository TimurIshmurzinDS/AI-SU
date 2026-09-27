"""Register existing source-backed station/HPP points as validated geometry."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(ROOT), str(PARSER)]

from backend.analytics.service import engine
from backend.gis.spatial_representations import register_representation

ENTITIES = PARSER / "storage/canonical/entities.jsonl"
MANIFESTS = PARSER / "storage/bronze/manifests"
STORE = PARSER / "storage/bronze/spatial_representations"
IRI_PREFIX = "https://aiforenergy.kz/id/entity/"


def _manifest_assets() -> tuple[dict[str, dict], str]:
    assets: dict[str, dict] = {}
    station_coordinate_asset = ""
    for path in MANIFESTS.rglob("*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        asset_id = str(document.get("asset_id") or "")
        if asset_id:
            assets[asset_id] = document
        if ((document.get("metadata") or {}).get("hydroposts_ibb_product") == "coordinates"
                and document.get("source_name") == "hydroposts-ibb"):
            station_coordinate_asset = asset_id
    return assets, station_coordinate_asset


def _asset_valid(document: dict) -> bool:
    path = Path(str(document.get("stored_path") or ""))
    expected = str(document.get("sha256") or "")
    if not path.is_file() or not expected:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == expected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    canonical = {
        item["entity_id"]: item
        for item in map(json.loads, ENTITIES.open(encoding="utf-8"))
    }
    with engine().connect() as connection:
        application_ids = {str(row.entity_id) for row in connection.execute(text("""
            SELECT e.entity_id FROM bridge_hydro_scope_entity b
            JOIN dim_entity e ON e.entity_id=b.entity_id
            WHERE e.entity_type IN ('hydrological_station','hydropower_plant')
        """))}
    assets, station_asset = _manifest_assets()
    created = Counter()
    existing = Counter()
    blockers: list[dict] = []
    planned: list[dict] = []
    for entity_id in sorted(application_ids):
        entity = canonical.get(entity_id, {})
        metadata = entity.get("metadata") or {}
        try:
            latitude, longitude = float(metadata["latitude"]), float(metadata["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            blockers.append({"canonical_id": entity_id, "blocker": "INVALID_SOURCE_COORDINATES"})
            continue
        entity_type = str(entity.get("entity_type"))
        if entity_type == "hydrological_station":
            asset_id = station_asset
            source_dataset = "HydroPosts_IBB / Координаты постов.xlsx"
            source_feature_id = str(metadata.get("post_code") or "")
            kind = "station"
            basis = ("Exact post_code row from registered HydroPosts_IBB coordinate workbook; "
                     "coordinates copied without geocoding or proximity matching")
        else:
            refs = [ref for ref in entity.get("source_refs") or []
                    if ref.get("source_name") == "datainfoparse-gem-energy"
                    and ref.get("asset_id") in assets
                    and _asset_valid(assets[str(ref.get("asset_id"))])]
            ref = refs[0] if refs else {}
            asset_id = str(ref.get("asset_id") or "")
            source_dataset = "DataInfoParse GEM hydropower snapshot"
            source_feature_id = str(metadata.get("gem_location_id") or "")
            kind = "hpp"
            basis = ("Exact GEM location identity and coordinates retained on canonical HPP; "
                     "no name-only geocoding or nearest-feature assignment")
        if not asset_id or not source_feature_id:
            blockers.append({"canonical_id": entity_id, "canonical_name": entity.get("canonical_name"),
                             "blocker": "SOURCE_COORDINATE_LOCATOR_MISSING"})
            continue
        planned.append({"canonical_id": entity_id, "entity_type": kind,
                        "asset_id": asset_id, "source_feature_id": source_feature_id})
        if not args.apply:
            continue
        before = set(STORE.glob("spatial-*.json"))
        try:
            register_representation(
                canonical_entity_iri=IRI_PREFIX + entity_id, entity_type=kind,
                geometry_role="PHYSICAL_GEOMETRY",
                geometry={"type": "Point", "coordinates": [longitude, latitude]},
                source_asset_id=asset_id, source_dataset=source_dataset,
                source_feature_id=source_feature_id, mapping_method="EXPLICIT_SOURCE_ID",
                identity_basis=basis, reviewer="deterministic-point-spatial-projection-v1",
            )
        except ValueError as exc:
            blockers.append({"canonical_id": entity_id,
                             "canonical_name": entity.get("canonical_name"),
                             "blocker": str(exc)})
            continue
        if set(STORE.glob("spatial-*.json")) == before:
            existing[kind] += 1
        else:
            created[kind] += 1
    print(json.dumps({
        "apply": args.apply, "planned": len(planned),
        "planned_by_type": dict(Counter(item["entity_type"] for item in planned)),
        "created": dict(created), "existing": dict(existing), "blockers": blockers,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
