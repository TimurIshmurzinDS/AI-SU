"""Read-only, scene-specific replay of archived Sentinel-2 water classifications."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
import sys
from urllib.parse import urlparse
import zipfile

import numpy as np
import rasterio
from rasterio.io import MemoryFile

from backend.eo.scene_spectral_replay import summarize_scene_pixels
from scripts.audit_delta_temporal_masks import _job_root, _read_json, audit_temporal_mask_change


def _effective_offset_from_probe(scale, declared_offset, probe):
    """Calculate corrected reflectance offset only from a strict JP2/COG probe."""
    try:
        difference = probe["difference_dn"]
        count = probe["calibration_unclipped_pixels"]
        samples = probe["samples"]
        if (type(difference) is not int or difference not in (0, 1000)
                or type(count) is not int or count < 3 or len(samples) < 3
                or any(type(row["original_dn"]) is not int or type(row["cog_dn"]) is not int
                       or row["original_dn"] - row["cog_dn"] != difference for row in samples)):
            raise ValueError
        result = float(declared_offset) + difference * float(scale)
        if not math.isfinite(result) or abs(result) > 1:
            raise ValueError
        return 0.0 if abs(result) < 1e-12 else result
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("SCENE_REPLAY_B11_CALIBRATION_UNVERIFIED") from exc


def _verify_b11(item):
    """Verify B11 native JP2/COG grid and translation, then return effective offset."""
    import rasterio
    from backend.eo.source_radiometry import probe_band, original_urls
    from backend.eo.open_archive import safe_open_asset

    assets = item.get("assets") or {}
    swir = next((assets[key] for key in ("swir", "swir16", "B11") if key in assets), None)
    jp2_asset = assets.get("green-jp2") or assets.get("B03.jp2")
    if not swir or not jp2_asset:
        raise ValueError("SCENE_REPLAY_B11_ASSET_MISSING")
    swir_href = str(swir.get("href") or "")
    if not safe_open_asset(swir_href):
        raise ValueError("SCENE_REPLAY_B11_COG_UNTRUSTED")
    jp2_path = urlparse(str(jp2_asset.get("href") or "")).path
    if not jp2_path.endswith("/R10m/B03.jp2"):
        raise ValueError("SCENE_REPLAY_B11_JP2_PATH_INVALID")
    original_b11 = "https://sentinel-s2-l2a.s3.amazonaws.com" + jp2_path.replace("/R10m/B03.jp2", "/R20m/B11.jp2")
    if urlparse(original_b11).hostname != "sentinel-s2-l2a.s3.amazonaws.com":
        raise ValueError("SCENE_REPLAY_B11_JP2_UNTRUSTED")
    rasters = swir.get("raster:bands") or []
    if len(rasters) != 1:
        raise ValueError("SCENE_REPLAY_B11_CALIBRATION_MISSING")
    calibration = rasters[0]
    scale, declared_offset = calibration.get("scale"), calibration.get("offset")
    if (not isinstance(scale, (int, float)) or not isinstance(declared_offset, (int, float))
            or not math.isclose(float(scale), .0001, rel_tol=0, abs_tol=1e-12)):
        raise ValueError("SCENE_REPLAY_B11_CALIBRATION_UNSUPPORTED")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT=60,
                      GDAL_HTTP_CONNECTTIMEOUT=15, GDAL_HTTP_MAX_RETRY=1,
                      CPL_VSIL_CURL_CHUNK_SIZE=65536, GDAL_NUM_THREADS="1", GDAL_CACHEMAX=128000000):
        with rasterio.open(original_b11) as original, rasterio.open(swir_href) as converted:
            probe = probe_band(original, converted)
    return {"original_href": original_b11, "cog_href": swir_href,
            "declared_offset": float(declared_offset), "scale": float(scale),
            "effective_offset": _effective_offset_from_probe(scale, declared_offset, probe),
            "probe": probe}


def _archive_scene_reader(scene, tile, calibration):
    """Read aligned B03/B08/B11/SCL windows from trusted public COG URLs."""
    from affine import Affine
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    from backend.eo.open_archive import safe_open_asset

    item = scene["raw_metadata"]
    assets = item.get("assets") or {}
    swir_asset = next((assets[key] for key in ("swir", "swir16", "B11") if key in assets), None)
    if not swir_asset:
        raise ValueError("SCENE_REPLAY_SWIR_ASSET_MISSING")
    bands = {"green": scene["bands"]["green"], "nir": scene["bands"]["nir"],
             "scl": scene["bands"]["scl"]}
    swir_cal = (swir_asset.get("raster:bands") or [{}])[0]
    bands["swir"] = {"href": swir_asset.get("href"), "scale": swir_cal.get("scale"),
                     "offset": calibration["b11_effective_offset"],
                     "nodata": swir_cal.get("nodata")}
    output = {}
    valid = np.ones((tile["height"], tile["width"]), dtype=bool)
    swir_valid = np.ones((tile["height"], tile["width"]), dtype=bool)
    with rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                      GDAL_HTTP_TIMEOUT=60, GDAL_HTTP_CONNECTTIMEOUT=15,
                      GDAL_HTTP_MAX_RETRY=2, GDAL_NUM_THREADS="1", GDAL_CACHEMAX=128000000):
        for key, spec in bands.items():
            href = spec["href"]
            if not safe_open_asset(href):
                raise ValueError("SCENE_REPLAY_UNTRUSTED_ASSET")
            with rasterio.open(href) as source:
                if source.count != 1 or source.crs is None:
                    raise ValueError("SCENE_REPLAY_INVALID_SOURCE_RASTER")
                if source.nodata != spec["nodata"]:
                    raise ValueError("SCENE_REPLAY_NODATA_MISMATCH")
                with WarpedVRT(source, crs=tile["crs"], transform=Affine(*tile["transform"]),
                               width=tile["width"], height=tile["height"], dtype="float32",
                               src_nodata=spec["nodata"], nodata=spec["nodata"],
                               resampling=Resampling.nearest if key == "scl" else Resampling.bilinear) as aligned:
                    values = aligned.read(1, masked=True)
            mask = ~np.ma.getmaskarray(values)
            raw = np.asarray(values.filled(spec["nodata"]), dtype="float32")
            band_valid = mask & np.isfinite(raw) & (raw != spec["nodata"])
            if key == "swir":
                swir_valid &= band_valid
            else:
                valid &= band_valid
            output[key] = raw.astype("uint8") if key == "scl" else raw * float(spec["scale"]) + float(spec["offset"])
    output["valid"] = valid
    output["swir_valid"] = swir_valid
    return {"green": output["green"], "nir": output["nir"],
            "swir_reflectance": output["swir"], "scl": output["scl"], "valid": valid}


def audit_scene_spectral_replay(archive_path: Path, job_id: str, month: str, scene_id: str,
                                *, spectral_reader=None, radiometry_verifier=None) -> dict:
    """Replay a scene only on pixels assigned to it by the immutable composite."""
    archive_path = Path(archive_path)
    years = sorted(int(month[:4]) + delta for delta in (-1, 1))
    comparator_months = [f"{year:04d}-{month[5:7]}" for year in years]
    if month[5:7] != "03":
        raise ValueError("SCENE_REPLAY_MARCH_COMPARATORS_REQUIRED")
    temporal = audit_temporal_mask_change(archive_path, job_id, (*comparator_months[:1], month, *comparator_months[1:]))
    with zipfile.ZipFile(archive_path, "r") as archive:
        root = _job_root(archive, job_id, comparator_months[0])
        catalogue_path = f"{root}/months/{month}/catalogue.json"
        catalogue = _read_json(archive, catalogue_path)
        matches = [row for row in catalogue.get("scenes", []) if row.get("scene_id") == scene_id]
        if len(matches) != 1:
            raise ValueError("SCENE_REPLAY_SCENE_NOT_UNIQUE_IN_CATALOGUE")
        scene = matches[0]
        item = scene.get("raw_metadata")
        if not isinstance(item, dict) or item.get("id") != scene_id:
            raise ValueError("SCENE_REPLAY_RAW_METADATA_MISSING")
        if radiometry_verifier is None:
            from backend.eo.source_radiometry import verify_scene
            b03_b08_evidence = verify_scene(item)
            b11_evidence = _verify_b11(item)
            radiometry = {"b03_b08": b03_b08_evidence,
                          "b11_effective_offset": b11_evidence["effective_offset"],
                          "b11": b11_evidence}
        else:
            radiometry = radiometry_verifier(scene)
        if spectral_reader is None:
            from backend.eo.open_archive import normalize_open_scene
            normalized = normalize_open_scene(
                item, radiometry_evidence=scene.get("radiometry_evidence") or radiometry["b03_b08"])
            spectral_reader = _archive_scene_reader
            scene = {**normalized, "raw_metadata": item}
        replay_arrays = []
        tile_count = 0
        month_prefix = f"{root}/months/{month}/"
        for name in archive.namelist():
            if (not name.startswith(month_prefix + "tile-") or not name.endswith(".tif")
                    or name.endswith(".target.tif")):
                continue
            tile_id = Path(name).stem
            metadata = _read_json(archive, month_prefix + tile_id + ".json").get("summary") or {}
            sources = [row for row in metadata.get("sources", []) if row.get("scene_id") == scene_id]
            if not sources:
                continue
            if len(sources) != 1:
                raise ValueError("SCENE_REPLAY_SOURCE_INDEX_NOT_UNIQUE")
            source = sources[0]
            index = int(source["source_index"])
            with MemoryFile(archive.read(name)) as mem, mem.open() as ds:
                classification, source_indices = ds.read(1), ds.read(2)
                tile = {"tile_id": tile_id, "crs": ds.crs, "transform": tuple(ds.transform)[:6],
                        "width": ds.width, "height": ds.height, "bounds": tuple(ds.bounds)}
            comparator_arrays = []
            for comp_month in comparator_months:
                comp_path = f"{root}/months/{comp_month}/{tile_id}.tif"
                try:
                    comp_bytes = archive.read(comp_path)
                except KeyError as exc:
                    raise ValueError("SCENE_REPLAY_COMPARATOR_TILE_MISSING") from exc
                with MemoryFile(comp_bytes) as mem, mem.open() as ds:
                    if (ds.crs != tile["crs"] or ds.width != tile["width"] or ds.height != tile["height"]
                            or tuple(ds.transform)[:6] != tile["transform"]):
                        raise ValueError("SCENE_REPLAY_COMPARATOR_GRID_MISMATCH")
                    comparator_arrays.append(ds.read(1))
            spectral = spectral_reader(scene, tile, radiometry)
            replay_arrays.append(summarize_scene_pixels(
                archived_classification=classification, source_indices=source_indices,
                selected_source_index=index, green_reflectance=spectral["green"],
                nir_reflectance=spectral["nir"], swir_reflectance=spectral["swir_reflectance"],
                scl=spectral["scl"], valid=spectral["valid"],
                comparator_2024=comparator_arrays[0], comparator_2026=comparator_arrays[1],
                swir_valid=spectral.get("swir_valid")))
            tile_count += 1
        if tile_count == 0:
            raise ValueError("SCENE_REPLAY_NO_ASSIGNED_TILES")
    keys = replay_arrays[0].keys()
    combined = {}
    for key in keys:
        values = [item_result[key] for item_result in replay_arrays]
        if isinstance(values[0], dict):
            counts = {}
            for mapping in values:
                for category, count in mapping.items():
                    counts[category] = counts.get(category, 0) + count
            combined[key] = dict(sorted(counts.items()))
        else:
            combined[key] = sum(values)
    return {"status": "PASS", "generated_at": datetime.now(timezone.utc).isoformat(),
            "archive_sha256": temporal["archive_sha256"], "job_id": job_id,
            "comparison_months": temporal["comparison_months"], "scene_id": scene_id,
            "month": month, "tiles_with_scene": tile_count, "radiometry": radiometry,
            "replay": combined,
            "interpretation": "SAME_SCENE_SPECTRAL_DIAGNOSTIC_NOT_INDEPENDENT_GROUND_TRUTH",
            "limitations": ["Replays only archived pixels assigned to this scene; it does not validate the AOI or total area.",
                            "NDWI and MNDWI share the same scene and are not independent reference labels.",
                            "SCL classes are algorithmic scene labels, not authoritative land cover."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--month", required=True)
    parser.add_argument("--scene-id", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = audit_scene_spectral_replay(args.archive, args.job_id, args.month, args.scene_id)
    except Exception as exc:
        result = {"status": "FAIL", "error": str(exc)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 0


if __name__ == "__main__":
    sys.exit(main())
