"""Build a source-backed Kazakhstan-only display mask for the web map."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import httpx
from shapely.geometry import box, mapping


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "frontend" / "public" / "data" / "kazakhstan-map-mask.geojson"
MANIFEST = ROOT / "frontend" / "public" / "data" / "kazakhstan-map-mask.manifest.json"
SOURCE_URL = "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip"


def main() -> int:
    response = httpx.get(SOURCE_URL, timeout=60, follow_redirects=True)
    response.raise_for_status()
    source_checksum = hashlib.sha256(response.content).hexdigest()
    with tempfile.TemporaryDirectory(prefix="ai-su-kazakhstan-boundary-") as folder:
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            archive.extractall(folder)
        shp = next(Path(folder).glob("*.shp"))
        frame = gpd.read_file(shp).to_crs("EPSG:4326")
    country_rows = frame[
        (frame.get("ADM0_A3") == "KAZ")
        | (frame.get("SOV_A3") == "KAZ")
        | (frame.get("ADMIN") == "Kazakhstan")
    ]
    if len(country_rows) != 1:
        raise RuntimeError(f"Expected one Kazakhstan boundary, got {len(country_rows)}")
    country = country_rows.geometry.iloc[0].buffer(0).simplify(0.005, preserve_topology=True)
    world = box(-180, -85, 180, 85)
    outside = world.difference(country)
    feature_collection = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"role": "OUTSIDE_KAZAKHSTAN_MASK"},
                "geometry": mapping(outside),
            },
            {
                "type": "Feature",
                "properties": {"role": "KAZAKHSTAN_BOUNDARY", "iso_a3": "KAZ"},
                "geometry": mapping(country),
            },
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(feature_collection, ensure_ascii=False, separators=(",", ":"))
    OUTPUT.write_text(encoded, encoding="utf-8")
    output_checksum = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    MANIFEST.write_text(json.dumps({
        "source": "Natural Earth 1:10m Admin 0 Countries",
        "source_url": SOURCE_URL,
        "source_checksum_sha256": source_checksum,
        "output": OUTPUT.relative_to(ROOT).as_posix(),
        "output_checksum_sha256": output_checksum,
        "selection": "ADM0_A3/SOV_A3=KAZ or ADMIN=Kazakhstan",
        "output_crs": "EPSG:4326",
        "simplification_tolerance_degrees": 0.005,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "license": "Natural Earth public domain",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "state": "BUILT",
        "bytes": OUTPUT.stat().st_size,
        "output_checksum_sha256": output_checksum,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
