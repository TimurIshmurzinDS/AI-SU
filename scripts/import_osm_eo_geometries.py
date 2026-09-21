"""Import named Ile–Balkhash hydro geometries and build explicit river EO corridors."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import httpx
from shapely.geometry import LineString, mapping
from shapely.ops import linemerge, polygonize, unary_union


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path.insert(0, str(PARSER_ROOT))
sys.path.insert(0, str(ROOT))

from src.canonical.entity_registry import EntityRegistry  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.core.enums import SourceOrigin  # noqa: E402
from src.ingestion.service import IngestionService  # noqa: E402
from src.storage.catalog import AssetCatalog  # noqa: E402
from backend.gis.spatial_representations import (  # noqa: E402
    register_representation,
    register_river_analysis_zone,
    register_waterbody_analysis_zone,
)
from backend.eo.geometry import validate_aoi  # noqa: E402


SOURCE_NAME = "OpenStreetMap Ile-Balkhash EO geometries"
settings.project_root = PARSER_ROOT
settings.storage_root = PARSER_ROOT / "storage"
ENDPOINTS = (
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)
BBOX = (40.5, 73.0, 47.5, 85.0)
TARGETS = (
    ("river", "Ili River", ("Ili", "Ile River", "Іле", "Или")),
    ("river", "Sharyn River", ("Charyn", "Sharyn", "Шарын", "Чарын")),
    ("river", "Shelek River", ("Shelek", "Chilik", "Shilik", "Шелек", "Шілік")),
    ("river", "Karatal River", ("Karatal", "Qaratal", "Қаратал", "Каратал")),
    ("river", "Aksu River", ("Aksu", "Ақсу", "Аксу")),
    ("river", "Lepsy River", ("Lepsy", "Lepsi", "Лепсі", "Лепсы")),
    ("river", "Koksu River", ("Koksu", "Köksu", "Көксу", "Коксу")),
    ("river", "Kurty River", ("Kurty", "Kurti", "Kürti", "Курты", "Курти", "Куртты", "Құрты", "Күрті")),
    ("river", "Turgen River", ("Turgen", "Türgen", "Турген", "Түрген")),
    ("river", "Kaskelen River", ("Kaskelen", "Qaskelen", "Qaskeleng", "Каскелен", "Қаскелең")),
    ("river", "Baskan River", ("Baskan", "Basqan", "Баскан", "Басқан")),
    ("river", "Bizhe", ("Bizhe", "Bidzhe", "Byzhy", "Биже", "Быжы")),
    ("river", "Uzyn Qaraghayly", ("Uzun-Agach", "Uzyn-Kargaly", "Uzyn-Qaraghayly", "Узын-Каргалы", "Ұзын Қарағайлы", "Ұзынқарғалы")),
    ("river", "Tekeli", ("Tekeli", "Текели")),
    ("river", "Prokhodnaya", ("Prokhodnaya", "Prokhodnaja", "Проходная")),
    ("river", "Bayankol", ("Bayankol", "Bajankol", "Bayynqol", "Байынқол", "Баянкол")),
    ("river", "Moyynty", ("Moyynty", "Mointo", "Mointy", "Mojynty", "Мойынты")),
    ("river", "Tentek", ("Tentek", "Tendzha", "Tyuntek", "Тентек")),
    ("river", "Karaturuk", ("Karaturuk", "Kara-Turuk", "Каратурук")),
    ("river", "Kumbel’", ("Kumbel’", "Kumbel'", "Кумбель", "Құмбел")),
    ("river", "Karkara", ("Karkara", "Karakara", "Karkyra", "Qarqara", "Каркара", "Қарқара")),
    ("river", "Bakanas", ("Bakanas", "Baqanas", "Баканас", "Бақанас")),
    ("reservoir", "Капшагайское водохранилище", ("Kapshagay", "Kapchagay", "Qapşağay reservoir", "Қапшағай су қоймасы", "Капшагайское водохранилище")),
    ("reservoir", "Bestyubinsk Reservoir", ("Bestyubinsk", "Bestubinsk", "Бестөбе су қоймасы", "Бестюбинское водохранилище")),
    ("reservoir", "Bartogay Reservoir", ("Bartogay", "Bartogai", "Бартогай су қоймасы", "Бартоғай су қоймасы")),
    ("lake", "Lake Balkhash", ("Lake Balkhash", "Lake Balqash", "Балқаш көлі", "Балхаш")),
    ("lake", "Sasyqköl", ("Sasyqköl", "Sasyqkol", "Lake Sasykkol", "Ozero Sasyk-Kul'", "Озеро Сасыкколь", "Сасықкөл")),
)


def _norm(value: object) -> str:
    return " ".join(str(value or "").casefold().replace("ё", "е").split())


def _query() -> str:
    south, west, north, east = BBOX
    river_names = "|".join(sorted({_norm(alias) for kind, _, aliases in TARGETS if kind == "river" for alias in aliases}))
    water_names = "|".join(sorted({_norm(alias) for kind, _, aliases in TARGETS if kind != "river" for alias in aliases}))
    return f'''[out:json][timeout:180];(
nwr["waterway"]["name"~"^({river_names})$",i]({south},{west},{north},{east});
nwr["natural"="water"]["name"~"({water_names})",i]({south},{west},{north},{east});
nwr["water"~"lake|reservoir"]["name"~"({water_names})",i]({south},{west},{north},{east});
);out body center geom;'''


def fetch() -> tuple[bytes, str]:
    errors = []
    for endpoint in ENDPOINTS:
        try:
            response = httpx.post(endpoint, data={"data": _query()}, headers={
                "User-Agent": "AI-For-Energy/1.0 EO geometry importer",
            }, timeout=240)
            response.raise_for_status()
            return response.content, endpoint
        except Exception as exc:
            errors.append(f"{endpoint}: {type(exc).__name__}")
    raise RuntimeError("All bounded Overpass requests failed: " + ", ".join(errors))


def _item_names(item: dict) -> set[str]:
    tags = item.get("tags") or {}
    return {_norm(tags.get(key)) for key in ("name", "name:en", "name:ru", "name:kk") if tags.get(key)}


def _target_for(item: dict) -> tuple[str, str, tuple[str, ...]] | None:
    names = _item_names(item)
    matches = [target for target in TARGETS if names & {_norm(alias) for alias in target[2]}]
    return matches[0] if len(matches) == 1 else None


def _lines(item: dict) -> list[LineString]:
    parts = []
    geometries = [item.get("geometry")] if item.get("geometry") else []
    geometries.extend(member.get("geometry") for member in item.get("members", []) if member.get("geometry"))
    for geometry in geometries:
        coordinates = [(point["lon"], point["lat"]) for point in geometry]
        if len(coordinates) >= 2:
            parts.append(LineString(coordinates))
    return parts


def extract_geometries(payload: dict) -> dict[tuple[str, str], dict]:
    grouped: dict[tuple[str, str], list[tuple[dict, list[LineString]]]] = defaultdict(list)
    for item in payload.get("elements", []):
        target = _target_for(item)
        parts = _lines(item)
        if target and parts:
            grouped[(target[0], target[1])].append((item, parts))
    result = {}
    for (kind, name), records in grouped.items():
        parts = [line for _, lines in records for line in lines]
        source_ids = sorted({f"{item['type']}/{item['id']}" for item, _ in records})
        if kind == "river":
            geometry = linemerge(unary_union(parts))
            if geometry.geom_type not in {"LineString", "MultiLineString"}:
                continue
        else:
            polygons = list(polygonize(unary_union(parts)))
            if not polygons:
                continue
            geometry = unary_union(polygons)
            if geometry.geom_type not in {"Polygon", "MultiPolygon"}:
                continue
        result[(kind, name)] = {"geometry": mapping(geometry), "source_ids": source_ids}
    return result


def _entity(registry: EntityRegistry, kind: str, name: str):
    exact = [entity for entity in registry.entities.values()
             if entity.entity_type == kind and _norm(entity.canonical_name) == _norm(name)]
    matches = exact or [entity for entity in registry.entities.values()
                        if entity.entity_type == kind
                        and _norm(name) in {_norm(alias) for alias in entity.aliases}]
    if len(matches) > 1:
        # GeoNames legitimately contains homonymous hydro features.  Re-runs
        # must keep the previously reviewed OSM-to-canonical mapping instead
        # of selecting a same-name object by proximity or insertion order.
        spatial_root = (
            PARSER_ROOT / "storage" / "bronze" / "spatial_representations"
        )
        linked_ids = set()
        for path in spatial_root.glob("spatial-*.json"):
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (
                document.get("validation_status") == "VALIDATED"
                and document.get("geometry_role") == "PHYSICAL_GEOMETRY"
                and document.get("source_dataset")
                == "OpenStreetMap Overpass named hydrography"
            ):
                linked_ids.add(
                    str(document.get("canonical_entity_iri") or "").rsplit("/", 1)[-1]
                )
        reviewed = [entity for entity in matches if entity.entity_id in linked_ids]
        if len(reviewed) == 1:
            return reviewed[0]
    if len(matches) != 1:
        raise ValueError(f"Canonical identity is not unique for {kind}:{name}: {len(matches)}")
    return matches[0]


def run(*, apply: bool, buffer_m: float, segment_radius_m: float,
        asset_id: str | None = None) -> dict:
    existing_asset = AssetCatalog().find_asset(asset_id) if asset_id else None
    if existing_asset:
        body = Path(existing_asset.stored_path or "").read_bytes()
        endpoint = existing_asset.source_url or "stored Raw snapshot"
    else:
        body, endpoint = fetch()
    payload = json.loads(body)
    geometries = extract_geometries(payload)
    asset = existing_asset
    if apply and asset is None:
        temp_root = PARSER_ROOT / "storage" / "temp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=temp_root, suffix=".json", delete=False) as stream:
            stream.write(body)
            snapshot = Path(stream.name)
        try:
            asset = IngestionService().ingest_local_file(
                snapshot, source_origin=SourceOrigin.API, source_name=SOURCE_NAME,
                region_hint="Ile-Balkhash Basin", source_url=endpoint,
                extra_metadata={"query_bbox": list(BBOX), "geometry_role": "PHYSICAL_GEOMETRY",
                                "license": "ODbL-1.0", "element_count": len(payload.get("elements", []))},
            )
        finally:
            snapshot.unlink(missing_ok=True)
    registry = EntityRegistry(PARSER_ROOT / "storage" / "canonical" / "entities.jsonl")
    published = []
    missing = []
    for kind, name, aliases in TARGETS:
        item = geometries.get((kind, name))
        if not item:
            missing.append(name)
            continue
        entity = _entity(registry, kind, name)
        record = {"entity_id": entity.entity_id, "name": entity.canonical_name,
                  "type": kind, "geometry_type": item["geometry"]["type"],
                  "source_feature_count": len(item["source_ids"])}
        if apply and asset:
            physical = register_representation(
                canonical_entity_iri=f"https://aiforenergy.kz/id/entity/{entity.entity_id}",
                entity_type=kind, geometry_role="PHYSICAL_GEOMETRY", geometry=item["geometry"],
                source_asset_id=asset.asset_id, source_dataset="OpenStreetMap Overpass named hydrography",
                source_feature_id=",".join(item["source_ids"]), mapping_method="REVIEWED_IDENTITY_MATCH",
                identity_basis=(f"Exact reviewed multilingual name match for {entity.canonical_name}; "
                                f"bounded to the Ile-Balkhash pilot region and preserved in the Raw snapshot."),
                reviewer="AI-For-Energy data pipeline", supersede_existing=True,
            )
            record["physical_spatial_id"] = physical["spatial_id"]
            if kind == "river":
                zone = register_river_analysis_zone(
                    physical_representation=physical, buffer_m=buffer_m,
                    segment_radius_m=segment_radius_m,
                    reviewer="AI-For-Energy data pipeline", supersede_existing=True,
                )
                record["eo_zone_spatial_id"] = zone["spatial_id"]
                record["buffer_m"] = buffer_m
                record["segment_radius_m"] = segment_radius_m
            else:
                try:
                    validate_aoi(
                        physical["canonical_entity_iri"], physical["geometry"],
                        physical["spatial_id"],
                    )
                except ValueError as exc:
                    if str(exc) not in {"AOI_AREA_LIMIT", "AOI_RASTER_WINDOW_LIMIT"}:
                        raise
                    zone = register_waterbody_analysis_zone(
                        physical_representation=physical, reviewer="AI-For-Energy data pipeline",
                        supersede_existing=True,
                    )
                    record["eo_zone_spatial_id"] = zone["spatial_id"]
        published.append(record)
    return {"state": "APPLIED" if apply else "DRY_RUN", "endpoint": endpoint,
            "source_asset_id": asset.asset_id if asset else None,
            "source_elements": len(payload.get("elements", [])),
            "published": published, "missing": missing}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--buffer-m", type=float, default=500.0)
    parser.add_argument("--segment-radius-m", type=float, default=9_000.0)
    parser.add_argument("--asset-id", help="Reuse a registered Raw Overpass snapshot")
    args = parser.parse_args()
    print(json.dumps(run(apply=args.apply, buffer_m=args.buffer_m,
                         segment_radius_m=args.segment_radius_m,
                         asset_id=args.asset_id), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
