"""Normalize an eight-basin GeoJSON into the AI-SU portable GIS contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any

from shapely.geometry import shape


DEFAULT_URL = "https://waterbalance.org.kz/input_data/Water%20management%20basins.geojson"
NAME_TO_ID = {
    "aral-syr darya": "ARAL_SYRDARYA",
    "balkhash-alakol": "BALKHASH_ALAKOL",
    "ertis": "IRTYSH",
    "irtysh": "IRTYSH",
    "yesil": "ISHIM",
    "ishim": "ISHIM",
    "nura-sarysu": "NURA_SARYSU",
    "tobyl-torgai": "TOBOL_TORGAI",
    "zhaiyk-caspian": "ZHAYIK_CASPIAN",
    "shu-talas": "SHU_TALAS",
}
ALIASES = {
    "ARAL_SYRDARYA": ["Aral-Syr Darya", "Арало-Сырдарьинский", "Арал-Сырдария"],
    "BALKHASH_ALAKOL": ["Balkhash-Alakol", "Балхаш-Алакольский", "Іле-Балқаш"],
    "IRTYSH": ["Ertis", "Irtysh", "Ертіс", "Иртышский"],
    "ISHIM": ["Yesil", "Ishim", "Есіл", "Ишимский"],
    "NURA_SARYSU": ["Nura-Sarysu", "Нура-Сарысуский", "Нұра-Сарысу"],
    "TOBOL_TORGAI": ["Tobyl-Torgai", "Тобол-Торгайский", "Тобыл-Торғай"],
    "ZHAYIK_CASPIAN": ["Zhaiyk-Caspian", "Жайык-Каспийский", "Жайық-Каспий"],
    "SHU_TALAS": ["Shu-Talas", "Шу-Таласский", "Шу-Талас"],
}


def _read(source: str) -> tuple[bytes, str]:
    path = Path(source)
    if path.is_file():
        return path.read_bytes(), path.resolve().as_uri()
    with urllib.request.urlopen(source, timeout=90) as response:
        return response.read(), source


def normalize(payload: dict[str, Any], *, source_url: str, checksum: str) -> dict[str, Any]:
    if payload.get("type") != "FeatureCollection":
        raise ValueError("basin source must be a FeatureCollection")
    features = []
    for source_feature in payload.get("features") or []:
        properties = dict(source_feature.get("properties") or {})
        supplied_id = str(properties.get("basin_id") or "").strip().upper()
        name = str(properties.get("BASIN_NAME") or properties.get("name") or "").strip()
        basin_id = supplied_id or NAME_TO_ID.get(name.casefold(), "")
        if basin_id not in ALIASES:
            raise ValueError(f"unknown water-management basin: {name or supplied_id}")
        geometry = shape(source_feature.get("geometry"))
        if geometry.geom_type not in {"Polygon", "MultiPolygon"} or not geometry.is_valid:
            raise ValueError(f"invalid polygon geometry: {basin_id}")
        locator = str(properties.get("BASIN_ID") or properties.get("source_locator") or basin_id)
        features.append({
            "type": "Feature",
            "id": basin_id,
            "properties": {
                "basin_id": basin_id,
                "name": name or ALIASES[basin_id][0],
                "aliases": list(dict.fromkeys([*(properties.get("aliases") or []), *ALIASES[basin_id]])),
                "source_locator": locator,
                "source_area_km2": properties.get("BASIN_AREA"),
            },
            "geometry": source_feature["geometry"],
        })
    if len(features) != 8 or {item["id"] for item in features} != set(ALIASES):
        raise ValueError("source must contain all eight Kazakhstan basin IDs exactly once")
    original = dict(payload.get("metadata") or {})
    official = original.get("derivation_method") == "OFFICIAL_TEXT_DERIVED_GEOMETRY"
    return {
        "type": "FeatureCollection",
        "metadata": {
            "source_asset_id": original.get("source_asset_id") or f"water-basins-{checksum[:16]}",
            "source_checksum": checksum,
            "source_url": original.get("source_url") or source_url,
            "source_version": original.get("source_version") or "source-published-geometry",
            "derivation_method": original.get("derivation_method") or "SOURCE_GEOJSON_NORMALIZATION",
            "review_status": original.get("review_status") or "SOURCE_PUBLISHED",
            "reviewers": original.get("reviewers") or ([] if not official else ["source-reviewer"]),
            "publisher": original.get("publisher") or "WaterBalance Kazakhstan / source publisher",
            "redistribution": "PRIVATE_DEPLOYMENT_REFERENCE",
            "crs": "EPSG:4326",
            "coverage": "ALL_EIGHT_KAZAKHSTAN_WATER_BASINS",
        },
        "features": sorted(features, key=lambda item: item["id"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=DEFAULT_URL)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw, source_url = _read(args.input)
    checksum = hashlib.sha256(raw).hexdigest()
    payload = json.loads(raw.decode("utf-8-sig"))
    normalized = normalize(payload, source_url=source_url, checksum=checksum)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(normalized, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(args.output), "features": 8, "source_sha256": checksum,
        "coverage": normalized["metadata"]["coverage"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
