"""Build a portable, source-traceable Kazakhstan hydropower map publication."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from shapely.geometry import Point, shape


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
if str(PARSER_ROOT) not in sys.path:
    sys.path.insert(0, str(PARSER_ROOT))

from src.importers.kz_hydro_registry import (  # noqa: E402
    clean,
    explicit_station_name,
    normalize_district,
    normalize_region,
    parse_coordinates,
    read_registry,
)


DEFAULT_REGISTRY = PARSER_ROOT / "Сводная (БИН, местоположение) (1) (1).xlsx"
DEFAULT_BASINS = ROOT / "frontend" / "public" / "data" / "kazakhstan-basin-boundaries.geojson"
DEFAULT_OUTPUT = ROOT / "backend" / "resources" / "kazakhstan-national-hydropower.geojson"
DEFAULT_MANIFEST = ROOT / "backend" / "resources" / "kazakhstan-national-hydropower.manifest.json"
GEM_OBJECT_ROOT = PARSER_ROOT / "storage" / "bronze" / "objects"

REGISTRY_SOURCE_NAME = "Kazakhstan renewable-energy hydropower registry"
GEM_SOURCE_NAME = "Global Energy Monitor Global Hydropower Tracker"
REGISTRY_SOURCE_URL = "operator-supplied national renewable-energy registry export"
GEM_SOURCE_URL = "https://globalenergymonitor.org/projects/global-hydropower-tracker/"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def _float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _first(row: dict[str, Any], *keys: str) -> str:
    return next((clean(row.get(key)) for key in keys if clean(row.get(key))), "")


def _load_basins(path: Path) -> tuple[list[tuple[str, Any]], str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    basins = []
    for feature in payload.get("features") or []:
        basin_id = clean((feature.get("properties") or {}).get("basin_id"))
        geometry = shape(feature.get("geometry"))
        if basin_id and not geometry.is_empty:
            basins.append((basin_id, geometry))
    if len(basins) != 8:
        raise RuntimeError(f"Expected eight basin boundaries, got {len(basins)}")
    return basins, _sha256(path)


def _basin_for(lon: float, lat: float, basins: Iterable[tuple[str, Any]]) -> str | None:
    point = Point(lon, lat)
    containing = [basin_id for basin_id, geometry in basins if geometry.covers(point)]
    return sorted(containing)[0] if containing else None


def _feature(
    *, feature_id: str, lon: float, lat: float, properties: dict[str, Any]
) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": feature_id,
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            key: value
            for key, value in properties.items()
            if value not in (None, "", [])
        },
    }


def _registry_features(
    path: Path, basins: list[tuple[str, Any]], checksum: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    rows = read_registry(path)
    features = []
    unresolved = []
    for row in rows:
        source_row = int(row["_source_row"])
        coordinates = parse_coordinates(row.get("Координаты"))
        source_record_id = f"kz-renewable-registry-hydro:row-{source_row}"
        if coordinates.get("latitude") is None or coordinates.get("longitude") is None:
            unresolved.append({
                "source_name": REGISTRY_SOURCE_NAME,
                "source_record_id": source_record_id,
                "source_row": source_row,
                "name": clean(row.get("Наименование организации")),
                "reason": (
                    "MULTIPLE_SOURCE_COORDINATES_REQUIRE_FACILITY_DISAMBIGUATION"
                    if coordinates.get("coordinate_quality") == "multi_point_source"
                    else "SOURCE_COORDINATES_MISSING_OR_UNPARSEABLE"
                ),
                "coordinate_quality": coordinates.get("coordinate_quality"),
                "raw_coordinates": coordinates.get("raw_coordinates"),
            })
            continue

        lat = float(coordinates["latitude"])
        lon = float(coordinates["longitude"])
        organization = clean(row.get("Наименование организации"))
        name, name_quality = explicit_station_name(
            organization,
            clean(row.get("Контакты")),
            source_row,
        )
        basin_id = _basin_for(lon, lat, basins)
        features.append(_feature(
            feature_id=f"kz-hpp:registry:{source_row}",
            lon=lon,
            lat=lat,
            properties={
                "name": name,
                "aliases": [organization] if organization != name else [],
                "entity_type": "hydropower_plant",
                "source_name": REGISTRY_SOURCE_NAME,
                "source_url": REGISTRY_SOURCE_URL,
                "source_record_id": source_record_id,
                "source_checksum": checksum,
                "source_locator": f"ВИЭ+!row={source_row}",
                "source_row": source_row,
                "coordinate_quality": coordinates.get("coordinate_quality"),
                "name_quality": name_quality,
                "capacity_mw": _float(row.get("Суммарная установленная мощность (МВт)")),
                "hydropower_type": clean(row.get("Тип ГЭС")),
                "commissioning_year": _float(row.get("Год ввода в эксплуатацию")),
                "organization": organization,
                "bin": clean(row.get("БИН")),
                "region": normalize_region(row.get("Регион")),
                "district": normalize_district(row.get("Район")),
                "basin_id": basin_id,
                "record_status": "SOURCE_REGISTRY_LISTING",
            },
        ))
    return features, unresolved, len(rows)


def _gem_candidates(root: Path) -> list[Path]:
    candidates = []
    for path in sorted(root.rglob("original.csv")):
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            header = next(csv.reader(handle), [])
        if "GEM location ID" in header and (
            "Country/area" in header or "Country/Area 1" in header
        ):
            candidates.append(path)
    return candidates


def _select_gem_snapshot(root: Path) -> Path:
    candidates = _gem_candidates(root)
    if not candidates:
        raise FileNotFoundError("No local GEM Global Hydropower Tracker CSV snapshot found")
    # Prefer the richest current schema; checksum makes the selected snapshot auditable.
    return max(candidates, key=lambda path: (
        "c85f443a" in str(path), path.stat().st_size, str(path),
    ))


def _gem_features(
    path: Path, basins: list[tuple[str, Any]], checksum: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows = [
        row for row in rows
        if _first(row, "Country/area", "Country/Area 1").casefold() == "kazakhstan"
        and _first(row, "Type").casefold() in {"", "hydropower"}
    ]
    features = []
    unresolved = []
    for index, row in enumerate(rows, start=1):
        location_id = _first(row, "GEM location ID") or f"row-{index}"
        unit_id = _first(row, "GEM unit/phase ID", "GEM unit ID")
        source_record_id = f"gem-hydropower:{unit_id or location_id}"
        lat = _float(_first(row, "Latitude"))
        lon = _float(_first(row, "Longitude"))
        name = _first(row, "Plant / Project name", "Project Name")
        if lat is None or lon is None or not (39 <= lat <= 56.5 and 45 <= lon <= 88.5):
            unresolved.append({
                "source_name": GEM_SOURCE_NAME,
                "source_record_id": source_record_id,
                "name": name,
                "reason": "SOURCE_COORDINATES_MISSING_OR_OUTSIDE_KAZAKHSTAN_EXTENT",
            })
            continue
        aliases = list(dict.fromkeys(filter(None, [
            _first(row, "Plant / Project name (local)", "Project Name (local lang/script)"),
            _first(row, "Plant / Project name (other)", "Other name(s)"),
        ])))
        features.append(_feature(
            feature_id=f"kz-hpp:gem:{unit_id or location_id}",
            lon=lon,
            lat=lat,
            properties={
                "name": name,
                "aliases": aliases,
                "entity_type": "hydropower_plant",
                "source_name": GEM_SOURCE_NAME,
                "source_url": GEM_SOURCE_URL,
                "source_record_id": source_record_id,
                "source_checksum": checksum,
                "source_locator": _first(row, "GEM.Wiki URL", "Wiki URL") or location_id,
                "gem_location_id": location_id,
                "gem_unit_id": unit_id,
                "coordinate_quality": _first(row, "Location accuracy", "Location Accuracy") or "source_reported",
                "capacity_mw": _float(_first(row, "Capacity (MW)")),
                "status": _first(row, "Status"),
                "commissioning_year": _float(_first(row, "Start year", "Start Year")),
                "hydropower_type": _first(row, "Technology", "Technology Type"),
                "river": _first(row, "River / Watercourse (hydropower only)", "River / Watercourse"),
                "operator": _first(row, "Operator(s)", "Operator"),
                "owner": _first(row, "Owner(s)", "Owner"),
                "region": _first(row, "Subnational unit (state, province)", "State/Province 1"),
                "district": _first(row, "Local area (taluk, county)", "Local Area 1"),
                "basin_id": _basin_for(lon, lat, basins),
                "record_status": "SOURCE_TRACKER_LISTING",
            },
        ))
    return features, unresolved, len(rows)


def build_publication(
    *, registry_path: Path = DEFAULT_REGISTRY, basin_path: Path = DEFAULT_BASINS,
    gem_path: Path | None = None, output_path: Path = DEFAULT_OUTPUT,
    manifest_path: Path = DEFAULT_MANIFEST,
) -> dict[str, Any]:
    basins, basin_checksum = _load_basins(basin_path)
    gem_path = gem_path or _select_gem_snapshot(GEM_OBJECT_ROOT)
    registry_checksum = _sha256(registry_path)
    gem_checksum = _sha256(gem_path)
    registry_features, registry_unresolved, registry_count = _registry_features(
        registry_path, basins, registry_checksum,
    )
    gem_features, gem_unresolved, gem_count = _gem_features(
        gem_path, basins, gem_checksum,
    )
    features = registry_features + gem_features
    unresolved = registry_unresolved + gem_unresolved
    basin_ids = sorted({
        feature["properties"]["basin_id"]
        for feature in features
        if feature["properties"].get("basin_id")
    })
    generated_at = datetime.now(timezone.utc).isoformat()
    metadata = {
        "title": "Kazakhstan national hydropower source publication",
        "country_code": "KZ",
        "review_status": "SOURCE_PUBLISHED",
        "geometry_role": "SOURCE_REPORTED_LOCATION",
        "crs": "EPSG:4326",
        "feature_count": len(features),
        "source_record_count": registry_count + gem_count,
        "unresolved_record_count": len(unresolved),
        "basin_count": len(basin_ids),
        "basin_ids": basin_ids,
        "basin_boundary_count": len(basins),
        "basin_boundary_checksum": basin_checksum,
        "generated_at": generated_at,
        "scope_note": (
            "All Kazakhstan records found in the two supplied source snapshots are retained. "
            "Only records with one unambiguous source coordinate are published as map points."
        ),
    }
    publication = {
        "type": "FeatureCollection",
        "metadata": metadata,
        "features": features,
    }
    manifest = {
        **metadata,
        "publication_path": str(output_path.relative_to(ROOT)),
        "source_record_count": registry_count + gem_count,
        "mapped_feature_count": len(features),
        "unresolved_record_count": len(unresolved),
        "sources": [
            {
                "source_name": REGISTRY_SOURCE_NAME,
                "path": str(registry_path.relative_to(ROOT)),
                "checksum_sha256": registry_checksum,
                "record_count": registry_count,
                "mapped_feature_count": len(registry_features),
            },
            {
                "source_name": GEM_SOURCE_NAME,
                "path": str(gem_path.relative_to(ROOT)),
                "checksum_sha256": gem_checksum,
                "record_count": gem_count,
                "mapped_feature_count": len(gem_features),
            },
        ],
        "unresolved_records": unresolved,
    }
    _write_json(output_path, publication)
    _write_json(manifest_path, manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--basins", type=Path, default=DEFAULT_BASINS)
    parser.add_argument("--gem", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    manifest = build_publication(
        registry_path=args.registry,
        basin_path=args.basins,
        gem_path=args.gem,
        output_path=args.output,
        manifest_path=args.manifest,
    )
    print(json.dumps({
        "mapped_feature_count": manifest["mapped_feature_count"],
        "source_record_count": manifest["source_record_count"],
        "unresolved_record_count": manifest["unresolved_record_count"],
        "basin_ids": manifest["basin_ids"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
