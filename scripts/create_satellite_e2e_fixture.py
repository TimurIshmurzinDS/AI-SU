"""Create a tiny deterministic GeoTIFF used only by browser acceptance tests."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    green = np.full((20, 20), 3500, dtype="uint16")
    nir = np.full((20, 20), 1200, dtype="uint16")
    scl = np.full((20, 20), 6, dtype="uint16")
    with rasterio.open(
        args.output,
        "w",
        driver="GTiff",
        width=20,
        height=20,
        count=3,
        dtype="uint16",
        crs="EPSG:4326",
        transform=from_origin(75.0, 44.1, 0.0005, 0.0005),
        nodata=0,
    ) as target:
        target.write(green, 1)
        target.write(nir, 2)
        target.write(scl, 3)
        target.set_band_description(1, "B03")
        target.set_band_description(2, "B08")
        target.set_band_description(3, "SCL")
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(json.dumps({"path": str(args.output.resolve()), "sha256": digest}))


if __name__ == "__main__":
    main()
