"""Build portable basin and administrative boundary assets for API and web fallback."""

from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import httpx
from shapely.geometry import mapping, shape


ROOT = Path(__file__).resolve().parents[1]
PUBLICATION_ROOT = (
    ROOT / "AI-For-Energy-parser" / "storage" / "publications" / "kazakhstan_water"
)
WEB_DATA_ROOT = ROOT / "frontend" / "public" / "data"
BASIN_SOURCE = PUBLICATION_ROOT / "basin_boundaries.geojson"
ADMIN_PUBLICATION = PUBLICATION_ROOT / "administrative_boundaries.geojson"
WEB_BASINS = WEB_DATA_ROOT / "kazakhstan-basin-boundaries.geojson"
WEB_REGIONS = WEB_DATA_ROOT / "kazakhstan-administrative-regions.geojson"
COUNTRY_MASK = WEB_DATA_ROOT / "kazakhstan-map-mask.geojson"
ADMIN_SOURCE_ROOT = (
    "https://raw.githubusercontent.com/arodionoff/geokz/main/"
    "inst/shape/kaz_admbnda_adm1_2024"
)
ADMIN_SOURCE_URL = "https://github.com/arodionoff/geokz/tree/main/inst/shape"


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def _country_geometry():
    payload = json.loads(COUNTRY_MASK.read_text(encoding="utf-8"))
    return shape(next(
        feature["geometry"]
        for feature in payload["features"]
        if feature.get("properties", {}).get("role") == "KAZAKHSTAN_BOUNDARY"
    ))


def build_web_basins() -> None:
    payload = json.loads(BASIN_SOURCE.read_text(encoding="utf-8"))
    payload["features"] = [
        {
            **feature,
            "geometry": mapping(
                shape(feature["geometry"]).simplify(0.01, preserve_topology=True)
            ),
        }
        for feature in payload["features"]
    ]
    payload.setdefault("metadata", {})["display_simplification_tolerance_degrees"] = 0.01
    _write_json(WEB_BASINS, payload)


def build_administrative_regions() -> None:
    with tempfile.TemporaryDirectory(prefix="ai-su-admin-boundaries-") as folder:
        checksums = []
        for extension in ("shp", "shx", "dbf", "prj", "cpg"):
            response = httpx.get(
                f"{ADMIN_SOURCE_ROOT}.{extension}", timeout=90, follow_redirects=True
            )
            response.raise_for_status()
            checksums.append(hashlib.sha256(response.content).hexdigest())
            (Path(folder) / f"kaz_admbnda_adm1_2024.{extension}").write_bytes(response.content)
        frame = gpd.read_file(
            Path(folder) / "kaz_admbnda_adm1_2024.shp", encoding="utf-8"
        ).to_crs("EPSG:4326")
    source_checksum = hashlib.sha256("".join(checksums).encode("ascii")).hexdigest()

    country_rows = frame.copy()
    if len(country_rows) < 17:
        raise RuntimeError(f"Expected Kazakhstan admin-1 coverage, got {len(country_rows)} rows")

    country = _country_geometry()
    region_features = []
    used_ids: set[str] = set()
    for index, (_, row) in enumerate(country_rows.iterrows(), start=1):
        geometry = row.geometry.buffer(0).intersection(country)
        if geometry.is_empty:
            continue
        raw_id = str(
            row.get("ADM1_PCODE")
            or row.get("KATO")
            or f"KZ-NE-{index:02d}"
        ).strip()
        region_id = raw_id if raw_id and raw_id.lower() != "nan" else f"KZ-NE-{index:02d}"
        if region_id in used_ids:
            region_id = f"{region_id}-{index:02d}"
        used_ids.add(region_id)
        names = [
            row.get("ADM1_RU"), row.get("ADM1_KK"), row.get("ADM1_EN")
        ]
        names = [str(value).strip() for value in names if value is not None and str(value).strip() and str(value).lower() != "nan"]
        name = names[0] if names else region_id
        region_features.append({
            "type": "Feature",
            "id": region_id,
            "properties": {
                "boundary_level": "region",
                "region_id": region_id,
                "name": name,
                "aliases": list(dict.fromkeys(names[1:])),
                "source_locator": str(row.get("KATO") or region_id),
            },
            "geometry": mapping(geometry.simplify(0.005, preserve_topology=True)),
        })

    generated_at = datetime.now(timezone.utc).isoformat()
    metadata = {
        "source_asset_id": f"geokz-admin1-2024-{source_checksum[:16]}",
        "source_checksum": source_checksum,
        "source_url": ADMIN_SOURCE_URL,
        "source_policy": "PUBLIC_SOURCE_SNAPSHOT",
        "source_version": "geokz kaz_admbnda_adm1_2024",
        "review_status": "SOURCE_PUBLISHED",
        "geometry_role": "CARTOGRAPHIC_ADMINISTRATIVE_BOUNDARY",
        "upstream_source": "HDX COD-AB Kazakhstan 2024, corrected in geokz",
        "crs": "EPSG:4326",
        "generated_at": generated_at,
        "feature_count": len(region_features) + 1,
    }
    publication = {
        "type": "FeatureCollection",
        "metadata": metadata,
        "features": [{
            "type": "Feature",
            "id": "KZ",
            "properties": {
                "boundary_level": "country",
                "country_code": "KZ",
                "name": "Kazakhstan",
            },
            "geometry": mapping(country),
        }, *region_features],
    }
    _write_json(ADMIN_PUBLICATION, publication)
    _write_json(WEB_REGIONS, {
        "type": "FeatureCollection",
        "metadata": {**metadata, "boundary_level": "region", "feature_count": len(region_features)},
        "features": region_features,
    })


def main() -> int:
    build_web_basins()
    build_administrative_regions()
    print(json.dumps({
        "basins": str(WEB_BASINS.relative_to(ROOT)),
        "regions": str(WEB_REGIONS.relative_to(ROOT)),
        "administrative_publication": str(ADMIN_PUBLICATION.relative_to(ROOT)),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
