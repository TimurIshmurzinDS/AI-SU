"""Explicit original-JP2/COG calibration evidence, never scene accuracy."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window


def metadata_checksum(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def load_evidence(root, item):
    """Local-only bounded read, bound to immutable raw metadata, no download."""
    record = Path(root) / "records" / (metadata_checksum(item) + ".json")
    if not record.exists():
        return None
    if record.is_symlink() or record.stat().st_size > 256000:
        raise ValueError("RADIOMETRY_EVIDENCE_FILE_INVALID")
    evidence = json.loads(record.read_text(encoding="utf-8"))
    if not isinstance(evidence, dict):
        raise ValueError("RADIOMETRY_EVIDENCE_SCHEMA_INVALID")
    checksum = evidence.pop("_sha256", None)
    if checksum != metadata_checksum(evidence):
        raise ValueError("RADIOMETRY_EVIDENCE_CHECKSUM_MISMATCH")
    validated_offsets(item, evidence)
    return evidence


def original_urls(item):
    """Pin public original assets to the exact STAC object path, not arbitrary URLs."""
    urls, parents = {}, set()
    for name, band in (("green", "B03"), ("nir", "B08")):
        parsed = urlparse(item["assets"][name + "-jp2"]["href"])
        if (parsed.scheme != "s3" or parsed.netloc != "sentinel-s2-l2a"
                or parsed.query or parsed.fragment
                or not re.fullmatch(r"/tiles/\d{1,2}/[C-X]/[A-Z]{2}/\d{4}/\d{1,2}/\d{1,2}/\d+/(?:R10m/)?" + band + r"\.jp2", parsed.path)):
            raise ValueError("RADIOMETRY_EVIDENCE_ORIGINAL_PATH_INVALID")
        parent = parsed.path.rsplit("/", 1)[0].removesuffix("/R10m")
        parents.add(parent)
        urls[name] = "https://sentinel-s2-l2a.s3.amazonaws.com" + parent + f"/R10m/{band}.jp2"
    if len(parents) != 1:
        raise ValueError("RADIOMETRY_EVIDENCE_ORIGINAL_TILE_MISMATCH")
    return urls, "https://roda.sentinel-hub.com/sentinel-s2-l2a" + parents.pop() + "/tileInfo.json"


def probe_band(original, converted):
    if (original.count != 1 or converted.count != 1 or original.dtypes != ("uint16",)
            or converted.dtypes != ("uint16",) or original.crs is None
            or original.crs != converted.crs or original.transform != converted.transform
            or original.shape != converted.shape):
        raise ValueError("RADIOMETRY_NATIVE_GRID_MISMATCH")
    overview = converted.read(1, out_shape=(128, 128), resampling=Resampling.nearest)
    candidates = np.argwhere((overview > 0) & (overview < 65535))
    if len(candidates) < 3:
        raise ValueError("RADIOMETRY_INSUFFICIENT_VALID_PIXELS")
    for index in np.linspace(0, len(candidates) - 1, min(8, len(candidates)), dtype=int):
        row, column = candidates[index]
        height, width = min(8, original.height), min(8, original.width)
        r = min(int((int(row) + .5) * original.height / 128), original.height - height)
        c = min(int((int(column) + .5) * original.width / 128), original.width - width)
        window = Window(c, r, width, height)
        a, b = original.read(1, window=window), converted.read(1, window=window)
        valid = (a > 0) & (b > 0) & (a < 65535) & (b < 65535)
        positions = np.argwhere(valid)
        if len(positions) < 3:
            continue
        # Earth Search preserves nodata=0 and clamps offset-corrected low
        # signals to DN=1. Those pixels cannot identify the translation.
        # See the provider's description, not an assumed numerical tolerance:
        # https://github.com/Element84/earth-search/discussions/26
        translated = np.maximum(a.astype("int32") - 1000, 1)
        informative = valid & (a > 1) & (b > 1)
        positions = np.argwhere(informative)
        if len(positions) < 3:
            if np.any(valid & (b != a) & (b != translated)):
                raise ValueError("RADIOMETRY_UNSUPPORTED_OR_INCONSISTENT_TRANSLATION")
            continue
        differences = np.unique(a[informative].astype("int32") - b[informative].astype("int32"))
        if len(differences) != 1 or int(differences[0]) not in (0, 1000):
            raise ValueError("RADIOMETRY_UNSUPPORTED_OR_INCONSISTENT_TRANSLATION")
        difference = int(differences[0])
        expected = translated if difference == 1000 else a
        if np.any(valid & (b != expected)):
            raise ValueError("RADIOMETRY_UNSUPPORTED_OR_INCONSISTENT_TRANSLATION")
        samples = []
        for number in (len(positions) // 4, len(positions) // 2, 3 * len(positions) // 4):
            rr, cc = map(int, positions[number])
            samples.append({"row": r + rr, "column": c + cc,
                            "original_dn": int(a[rr, cc]), "cog_dn": int(b[rr, cc])})
        return {"grid": {"crs": str(original.crs), "transform": list(original.transform)[:6],
                         "width": original.width, "height": original.height},
                "window": [c, r, width, height], "valid_window_pixels": int(valid.sum()),
                "calibration_unclipped_pixels": int(informative.sum()),
                "clipped_window_pixels": int((valid & (b == 1)).sum()) if difference == 1000 else 0,
                "clipping_policy_source": "https://github.com/Element84/earth-search/discussions/26",
                "original_patch_sha256": hashlib.sha256(a.tobytes()).hexdigest(),
                "cog_patch_sha256": hashlib.sha256(b.tobytes()).hexdigest(),
                "difference_dn": int(differences[0]), "samples": samples}
    raise ValueError("RADIOMETRY_INSUFFICIENT_VALID_PIXELS")


def validated_offsets(item, evidence):
    try:
        if (evidence["schema"] != "earth-search-radiometry-evidence/v1"
                or evidence["metadata_sha256"] != metadata_checksum(item)
                or evidence["scene_id"] != item["id"]
                or evidence["product_uri"] != item["properties"]["s2:product_uri"]
                or evidence["original_product_name"] + ".SAFE" != evidence["product_uri"]):
            raise ValueError("RADIOMETRY_EVIDENCE_IDENTITY_MISMATCH")
        urls, info_url = original_urls(item)
        if (evidence["tile_info_url"] != info_url
                or not isinstance(evidence["tile_info_sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", evidence["tile_info_sha256"])):
            raise ValueError("RADIOMETRY_EVIDENCE_TILE_INFO_INVALID")
        parts = urlparse(urls["green"]).path.split("/")
        zone = int(parts[2])
        if not 1 <= zone <= 60:
            raise ValueError("RADIOMETRY_EVIDENCE_UTM_ZONE_INVALID")
        expected_crs = f"EPSG:{(32600 if parts[3] >= 'N' else 32700) + zone}"
        previous_grid = None
        offsets = {}
        for name in ("green", "nir"):
            record = evidence["bands"][name]
            grid, window = record["grid"], record["window"]
            if (grid["crs"] != expected_crs
                    or any(type(grid[k]) is not int or not 1 <= grid[k] <= 20000 for k in ("width", "height"))
                    or len(grid["transform"]) != 6
                    or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                           for v in grid["transform"])
                    or [grid["transform"][i] for i in (0, 1, 3, 4)] != [10, 0, 0, -10]
                    or (previous_grid is not None and previous_grid != grid)):
                raise ValueError("RADIOMETRY_EVIDENCE_GRID_INVALID")
            previous_grid = grid
            if (len(window) != 4 or any(type(v) is not int for v in window)
                    or window[0] < 0 or window[1] < 0 or not 1 <= window[2] <= 8 or not 1 <= window[3] <= 8
                    or window[0] + window[2] > grid["width"] or window[1] + window[3] > grid["height"]
                    or type(record["valid_window_pixels"]) is not int
                    or not 3 <= record["valid_window_pixels"] <= window[2] * window[3]):
                raise ValueError("RADIOMETRY_EVIDENCE_WINDOW_INVALID")
            for hash_field in ("original_patch_sha256", "cog_patch_sha256"):
                if not isinstance(record[hash_field], str) or not re.fullmatch(r"[0-9a-f]{64}", record[hash_field]):
                    raise ValueError("RADIOMETRY_EVIDENCE_PATCH_HASH_INVALID")
            declared = item["assets"][name]["raster:bands"][0]
            if (not math.isclose(declared["scale"], .0001, rel_tol=0, abs_tol=1e-12)
                    or not math.isclose(declared["offset"], -.1, rel_tol=0, abs_tol=1e-12)
                    or record["cog_href"] != item["assets"][name]["href"]
                    or record["original_href"] != urls[name]):
                raise ValueError("RADIOMETRY_EVIDENCE_BAND_MISMATCH")
            difference = record["difference_dn"]
            samples = record["samples"]
            if type(difference) is not int or difference not in (0, 1000) or len(samples) < 3:
                raise ValueError("RADIOMETRY_EVIDENCE_TRANSLATION_INVALID")
            if len({(s["row"], s["column"]) for s in samples}) < 3:
                raise ValueError("RADIOMETRY_EVIDENCE_SAMPLES_NOT_DISTINCT")
            for sample in samples:
                if (type(sample["row"]) is not int or type(sample["column"]) is not int
                        or not window[1] <= sample["row"] < window[1] + window[3]
                        or not window[0] <= sample["column"] < window[0] + window[2]
                        or type(sample["original_dn"]) is not int or type(sample["cog_dn"]) is not int
                        or not 0 < sample["original_dn"] < 65535 or not 0 < sample["cog_dn"] < 65535
                        or sample["original_dn"] - sample["cog_dn"] != difference):
                    raise ValueError("RADIOMETRY_EVIDENCE_PIXEL_MISMATCH")
            offsets[name] = float(difference * declared["scale"] + declared["offset"])
        return offsets
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("RADIOMETRY_EVIDENCE_INVALID") from exc


def verify_scene(item):
    """Network reads only on an explicit verifier invocation, never in normalize."""
    from .open_archive import safe_open_asset
    urls, info_url = original_urls(item)
    if any(not safe_open_asset(item["assets"][name]["href"]) for name in ("green", "nir")):
        raise ValueError("RADIOMETRY_UNTRUSTED_COG_ASSET")
    with urlopen(info_url, timeout=30) as response:
        if urlparse(response.url).hostname != "roda.sentinel-hub.com":
            raise ValueError("RADIOMETRY_UNTRUSTED_TILE_INFO_REDIRECT")
        payload = response.read(512001)
        if len(payload) > 512000:
            raise ValueError("RADIOMETRY_TILE_INFO_BUDGET_EXCEEDED")
        info = json.loads(payload)
    if info["productName"] + ".SAFE" != item["properties"]["s2:product_uri"]:
        raise ValueError("RADIOMETRY_ORIGINAL_PRODUCT_MISMATCH")
    bands = {}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT=60,
                      GDAL_HTTP_CONNECTTIMEOUT=15, GDAL_HTTP_MAX_RETRY=1,
                      CPL_VSIL_CURL_CHUNK_SIZE=65536, GDAL_NUM_THREADS="1", GDAL_CACHEMAX=128000000):
        for name in ("green", "nir"):
            cog = item["assets"][name]["href"]
            with rasterio.open(urls[name]) as original, rasterio.open(cog) as converted:
                bands[name] = {**probe_band(original, converted), "original_href": urls[name], "cog_href": cog}
    evidence = {"schema": "earth-search-radiometry-evidence/v1",
                "generated_at": datetime.now(timezone.utc).isoformat(), "scene_id": item["id"],
                "metadata_sha256": metadata_checksum(item), "product_uri": item["properties"]["s2:product_uri"],
                "original_product_name": info["productName"], "tile_info_url": info_url,
                "tile_info_sha256": hashlib.sha256(payload).hexdigest(), "bands": bands,
                "limitations": ["Small same-product DN translation checks, not water-classification accuracy."]}
    validated_offsets(item, evidence)
    return evidence
