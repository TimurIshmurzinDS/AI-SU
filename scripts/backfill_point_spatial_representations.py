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
from src.canonical.entity_registry import EntityRegistry
from src.importers.kz_hydro_registry import SHEET_NAME, parse_coordinates, read_registry

ENTITIES = PARSER / "storage/canonical/entities.jsonl"
MANIFESTS = PARSER / "storage/bronze/manifests"
STORE = PARSER / "storage/bronze/spatial_representations"
IRI_PREFIX = "https://aiforenergy.kz/id/entity/"
REGISTRY_ASSET_ID = "asset_7655c542232d4c689870715ede2acfce"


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


def _registry_evidence(asset_id: str) -> dict[int, str]:
    """Index immutable workbook evidence by its exact Excel row locator."""
    path = PARSER / "storage/evidence" / asset_id / "evidence.jsonl"
    result: dict[int, str] = {}
    if not path.is_file():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
            locator = item.get("locator") or {}
            if item.get("kind") == "table_row" and locator.get("sheet") == SHEET_NAME:
                result[int(locator["row"])] = str(item["evidence_id"])
        except (KeyError, TypeError, ValueError):
            continue
    return result


def _registry_coordinate_rows(asset: dict) -> dict[int, dict]:
    path = Path(str(asset.get("stored_path") or ""))
    return {int(row["_source_row"]): row for row in read_registry(path)}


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
    registry_asset = assets.get(REGISTRY_ASSET_ID, {})
    registry_rows = (
        _registry_coordinate_rows(registry_asset)
        if registry_asset and _asset_valid(registry_asset) else {}
    )
    registry_evidence = _registry_evidence(REGISTRY_ASSET_ID)
    registry = EntityRegistry(ENTITIES)
    canonical_changed = False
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
            variants = [
                variant for variant in metadata.get("coordinate_variants") or []
                if variant.get("source_asset_id") in assets
                and _asset_valid(assets[str(variant.get("source_asset_id"))])
                and abs(float(variant.get("latitude")) - latitude) <= 1e-8
                and abs(float(variant.get("longitude")) - longitude) <= 1e-8
            ]
            if variants:
                variant = variants[0]
                asset_id = str(variant["source_asset_id"])
                source_dataset = "Official HPP coordinate evidence"
                source_feature_id = str(
                    variant.get("source_url")
                    or variant.get("coordinate_role")
                    or entity_id
                )
                basis = (
                    "Exact source_asset_id and coordinate pair retained in the canonical coordinate "
                    "variant from an official HPP document; no geocoding or proximity match"
                )
            source_row = metadata.get("source_row")
            if (metadata.get("source_name") == "kz-renewable-registry-hydro"
                    and not variants and source_row is not None and int(source_row) in registry_rows):
                row = registry_rows[int(source_row)]
                parsed = parse_coordinates(row.get("Координаты"))
                source_lat = parsed.get("latitude")
                source_lon = parsed.get("longitude")
                evidence_id = registry_evidence.get(int(source_row))
                if (source_lat is None or source_lon is None
                        or abs(float(source_lat) - latitude) > 1e-8
                        or abs(float(source_lon) - longitude) > 1e-8
                        or not evidence_id):
                    blockers.append({
                        "canonical_id": entity_id,
                        "canonical_name": entity.get("canonical_name"),
                        "blocker": "SPATIAL_SOURCE_ASSET_UNAVAILABLE",
                        "source_row": source_row,
                    })
                    continue
                asset_id = REGISTRY_ASSET_ID
                source_dataset = "Kazakhstan renewable registry / ВИЭ+"
                source_feature_id = f"ВИЭ+:row:{int(source_row)}"
                basis = (
                    "Exact canonical registry source_row, organization identity and coordinate cell "
                    "verified against the checksum-pinned ВИЭ+ workbook; no geocoding or proximity match"
                )
                if args.apply:
                    canonical_entity = registry.entities[entity_id]
                    before_refs = [ref.model_dump(mode="json") for ref in canonical_entity.source_refs]
                    registry._add_source_ref(
                        canonical_entity,
                        asset_id=asset_id,
                        source_name="kz-renewable-registry-hydro",
                        raw_name=str(entity.get("canonical_name") or ""),
                        evidence_ids=[evidence_id],
                    )
                    after_refs = [ref.model_dump(mode="json") for ref in canonical_entity.source_refs]
                    canonical_changed = canonical_changed or after_refs != before_refs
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
    if args.apply and canonical_changed:
        registry.save()
    print(json.dumps({
        "apply": args.apply, "planned": len(planned),
        "planned_by_type": dict(Counter(item["entity_type"] for item in planned)),
        "created": dict(created), "existing": dict(existing), "blockers": blockers,
        "registry_asset_id": REGISTRY_ASSET_ID,
        "registry_source_checksum": registry_asset.get("sha256"),
        "canonical_source_refs_updated": canonical_changed,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
