"""Explicit bounded CDSE connectivity test; never produces scientific evidence."""
from __future__ import annotations

import argparse
import json
import time
from urllib.parse import urlparse

from .config import load_eo_config
from .provider import CopernicusDataSpaceAdapter
from .provider_status import save_probe
from .diagnostics import sanitize_remote_error
from .raster_session import cdse_raster_env

TEST_AOI = {"type": "Polygon", "coordinates": [[
    [14.40, 50.00], [14.42, 50.00], [14.42, 50.02],
    [14.40, 50.02], [14.40, 50.00],
]]}


def _small_window(href: str, options: dict[str, str], *,
                  band: str, set_stage) -> dict:
    import rasterio
    from rasterio.windows import Window

    started = time.monotonic()
    set_stage(f"RASTERIO_OPEN_{band}")
    with cdse_raster_env(options):
        with rasterio.open(href) as src:
            set_stage(f"WINDOW_READ_{band}")
            width, height = min(32, src.width), min(32, src.height)
            values = src.read(1, window=Window(0, 0, width, height))
            result = {"driver": src.driver, "crs": str(src.crs),
                      "resolution": [float(v) for v in src.res],
                      "window_dimensions": [width, height],
                      "array_bytes_not_network_transfer": values.nbytes,
                      "elapsed_ms": round((time.monotonic() - started) * 1000)}
    return result


def run_live_smoke(*, config=None, adapter=None) -> dict:
    stage = "CONFIG_CHECK"
    stac_ok = False

    def set_stage(value: str) -> None:
        nonlocal stage
        stage = value

    try:
        config = config or load_eo_config()
        if not config.enabled:
            raise RuntimeError("EO_PROVIDER_DISABLED")
        adapter = adapter or CopernicusDataSpaceAdapter(enabled=True, config=config)
        stage = "STAC_SEARCH"
        scenes = adapter.search_scenes(TEST_AOI, "2025-05-01", "2025-05-10", limit=1)
        stac_ok = True
        if not scenes:
            save_probe(stac_reachable=True, asset_access_ready=False,
                       stage="STAC_SEARCH")
            return {"success": True, "provider": "copernicus_stac", "test_aoi_only": True,
                    "scene_count": 0, "raster_reads": []}
        scene = scenes[0]
        stage = "ASSET_RESOLUTION"
        assets = adapter.resolve_assets(scene)
        report = {"success": True, "provider": "copernicus_stac", "test_aoi_only": True,
                  "scene_id": scene.scene_id, "datetime": scene.acquisition_datetime,
                  "cloud_cover": scene.cloud_cover,
                  "assets": {key: {"scheme": urlparse(value.href).scheme,
                                   "host": urlparse(value.href).hostname}
                             for key, value in scene.assets.items()},
                  "raster_reads": []}
        stage = "S3_AUTH_SETUP"
        options = config.rasterio_options()
        # Construct the scoped session before attributing errors to raster open.
        cdse_raster_env(options)
        for key in ("B03_10m", "B08_10m"):
            band = "B03" if key == "B03_10m" else "B08"
            result = _small_window(assets[key].href, options, band=band,
                                   set_stage=set_stage)
            report["raster_reads"].append({"asset": key, "success": True, **result})
        save_probe(stac_reachable=True, asset_access_ready=True,
                   stage="WINDOW_READ_B08")
        report["result"] = "ASSET_ACCESS_READY"
        return report
    except Exception as exc:
        diagnostic = sanitize_remote_error(exc, stage)
        save_probe(stac_reachable=stac_ok, asset_access_ready=False,
                   error=diagnostic["error_code"] != "S3_CREDENTIALS_MISSING",
                   stage=diagnostic["stage"], error_code=diagnostic["error_code"])
        return diagnostic


def main() -> None:
    parser = argparse.ArgumentParser(description="Bounded CDSE test (1 STAC, 2 x 32px windows)")
    parser.add_argument("--live", action="store_true", help="Explicitly allow bounded external reads")
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required")
    print("Provider: Copernicus Data Space; endpoint: stac.dataspace.copernicus.eu")
    print("Sent: TEST_AOI bbox around Prague, 2025-05-01..2025-05-10, sentinel-2-l2a")
    print("Credentials: configured=" + str(load_eo_config().credentials_configured).lower())
    print("Expected: 1 STAC search, at most 2 raster 32x32 window reads")
    result = run_live_smoke()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
