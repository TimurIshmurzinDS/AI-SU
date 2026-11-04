"""Same-month JRC/Sentinel classification agreement, never ground-truth accuracy.

Uses all verified archive tiles and exact AOI intersections in EPSG:6933.
Run as ``python -m scripts.compare_jrc_open_water --help``.
"""
from __future__ import annotations

import argparse
import calendar
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

import numpy as np
import rasterio
from rasterio.features import shapes
from rasterio.warp import reproject, Resampling
from shapely.geometry import shape, box
from shapely.ops import unary_union

from backend.eo import archive_jobs as jobs

SCOPES = ("BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA")


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def compare_month(archive_root: Path, month: str, reference_manifest: Path) -> dict:
    if not re.fullmatch(r"202[234]-(0[1-9]|1[012])", month):
        raise ValueError("REFERENCE_MONTH_UNSUPPORTED")
    reference_manifest = Path(reference_manifest).resolve(strict=True)
    reference = json.loads(reference_manifest.read_text(encoding="utf-8"))
    if reference.get("schema") != "jrc-monthly-reference/v1" or reference.get("month") != month:
        raise ValueError("REFERENCE_MONTH_OR_SCHEMA_MISMATCH")
    if not reference.get("files"):
        raise ValueError("REFERENCE_FILES_MISSING")
    paths = []
    for item in reference["files"]:
        relative = Path(item["relative_path"])
        path = (reference_manifest.parent / relative).resolve(strict=True)
        if (relative.is_absolute() or ".." in relative.parts
                or not path.is_relative_to(reference_manifest.parent)
                or any(p.is_symlink() for p in (reference_manifest.parent / relative,
                                               *(reference_manifest.parent / relative).parents))):
            raise ValueError("REFERENCE_PATH_INVALID")
        if path in paths:
            raise ValueError("REFERENCE_DUPLICATE_FILE")
        if path.stat().st_size != item["bytes"] or sha256(path) != item["sha256"]:
            raise ValueError("REFERENCE_INTEGRITY_MISMATCH")
        paths.append(path)
    selected = {}
    for job in sorted(Path(archive_root).glob("open-s2-*")):
        plan = jobs._load(job / "plan.json")
        scope = plan["provenance"].get("scope")
        if scope not in SCOPES or month not in plan["months"]:
            continue
        if scope in selected:
            raise ValueError("REFERENCE_AMBIGUOUS_SCOPE")
        year, number = map(int, month.split("-"))
        last = f"{month}-{calendar.monthrange(year, number)[1]:02d}"
        if plan["start"] > month + "-01" or plan["end"] < last:
            raise ValueError("REFERENCE_REQUIRES_FULL_CALENDAR_MONTH")
        selected[scope] = (job, plan)
    if set(selected) != set(SCOPES):
        raise ValueError("REFERENCE_REQUIRED_SCOPES_MISSING")
    rows = []
    with ExitStack() as stack:
        rasters = [stack.enter_context(rasterio.open(path)) for path in paths]
        for raster in rasters:
            if (raster.count != 1 or raster.dtypes != ("uint8",) or str(raster.crs) != "EPSG:4326"
                    or raster.transform.b != 0 or raster.transform.d != 0):
                raise ValueError("REFERENCE_RASTER_FORMAT_INVALID")
        footprint = unary_union([box(*raster.bounds) for raster in rasters])
        for scope in SCOPES:
            job, plan = selected[scope]
            if not footprint.covers(shape(plan["grid"]["geometry"])):
                raise ValueError("REFERENCE_AOI_COVERAGE_INCOMPLETE")
            summary = jobs.load_month_result(job, month, verify_masks=True)
            matrix = np.zeros((3, 3), dtype="float64")
            aoi_area = 0.
            checkpoints = []
            for tile in plan["grid"]["tiles"]:
                aoi = shape(tile["geometry_projected"])
                if tile["crs"] != "EPSG:6933":
                    raise ValueError("REFERENCE_REQUIRES_EQUAL_AREA_GRID")
                aoi_area += aoi.area
                if jobs._checkpoint(job, month, tile) is None:
                    raise ValueError("REFERENCE_SENTINEL_INTEGRITY_MISMATCH")
                source = job / "months" / month / f"{tile['tile_id']}.tif"
                checkpoints.append({"tile_id": tile["tile_id"], "sha256": sha256(source)})
                with rasterio.open(source) as raster:
                    if (raster.count != 2 or raster.dtypes != ("uint16", "uint16")
                            or str(raster.crs) != tile["crs"]
                            or (raster.height, raster.width) != (tile["height"], tile["width"])
                            or list(raster.transform)[:6] != tile["transform"]):
                        raise ValueError("REFERENCE_SENTINEL_GRID_INVALID")
                    sentinel = raster.read(1)
                    if not np.isin(sentinel, [0, 1, 2, 255]).all():
                        raise ValueError("REFERENCE_SENTINEL_CLASSES_INVALID")
                    jrc = np.zeros(sentinel.shape, dtype="uint8")
                    for reference_raster in rasters:
                        candidate = np.zeros(sentinel.shape, dtype="uint8")
                        reproject(source=rasterio.band(reference_raster, 1), destination=candidate,
                                  src_nodata=0, dst_nodata=0,
                                  dst_crs=raster.crs, dst_transform=raster.transform,
                                  resampling=Resampling.nearest, num_threads=1)
                        if np.any((jrc != 0) & (candidate != 0) & (jrc != candidate)):
                            raise ValueError("REFERENCE_OVERLAP_CONFLICT")
                        jrc[candidate != 0] = candidate[candidate != 0]
                    if not np.isin(jrc, [0, 1, 2]).all():
                        raise ValueError("REFERENCE_JRC_CLASSES_INVALID")
                    pairs = np.where(sentinel == 255, 255, sentinel * 3 + jrc).astype("uint8")
                    for geometry, value in shapes(pairs, transform=raster.transform):
                        area = shape(geometry).intersection(aoi).area
                        if value == 255:
                            if area > max(1e-5, aoi.area * 1e-12):
                                raise ValueError("REFERENCE_OUTSIDE_CLASS_INTERSECTS_AOI")
                        else:
                            matrix[int(value) // 3, int(value) % 3] += area / 1_000_000
            area_km2 = aoi_area / 1_000_000
            if not np.isclose(matrix.sum(), area_km2, rtol=1e-9, atol=1e-6):
                raise ValueError("REFERENCE_AREA_ACCOUNTING_MISMATCH")
            common = matrix[1:, 1:].sum()
            water_union = matrix[2, 2] + matrix[1, 2] + matrix[2, 1]
            water_sum = 2 * matrix[2, 2] + matrix[1, 2] + matrix[2, 1]
            rows.append({
                "scope": scope, "job_id": job.name, "month": month,
                "reference_geographic_coverage": "FULL_AOI",
                "aoi_area_km2": area_km2, "joint_valid_area_km2": float(common),
                "sentinel_valid_fraction": float(matrix[1:, :].sum() / area_km2),
                "jrc_valid_fraction": float(matrix[:, 1:].sum() / area_km2),
                "joint_valid_fraction": float(common / area_km2),
                "agreement_fraction": float((matrix[1, 1] + matrix[2, 2]) / common) if common else None,
                "water_iou": float(matrix[2, 2] / water_union) if water_union else None,
                "water_dice": float(2 * matrix[2, 2] / water_sum) if water_sum else None,
                "area_matrix_km2": matrix.tolist(),
                "plan_sha256": sha256(job / "plan.json"),
                "month_result_sha256": sha256(job / "months" / month / "result.json"),
                "aoi_geometry_sha256": plan["grid"]["geometry_sha256"],
                "sentinel_quality_state": summary.get("state"),
                "classification_tiles": checkpoints,
            })
    return {
        "schema": "jrc-sentinel-month-comparison/v1", "method_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(), "month": month,
        "comparison_scope": "CLASSIFIED_CANDIDATE_WATER_WITHIN_SEARCH_AOI",
        "method": "NEAREST_REFERENCE_REPROJECTION_AND_PAIR_POLYGON_INTERSECTION_EPSG6933",
        "ground_truth": False, "classes": {"0": "unknown", "1": "dry", "2": "water"},
        "matrix_axes": {"rows": "Sentinel-2", "columns": "JRC"},
        "reference_manifest_sha256": sha256(reference_manifest), "reference": reference,
        "attribution": "Source: EC JRC/Google",
        "citation": "https://doi.org/10.1038/nature20584", "scopes": rows,
        "limitations": [
            "Independent product agreement, not ground-truth accuracy or scientific validation.",
            "All classes compared within search AOIs, not final connected-target lake area.",
            "Unknown observations excluded from agreement denominators, never assumed dry.",
            "Landsat/JRC and Sentinel composites differ in observation times, resolution and algorithms.",
            "Nearest reprojection and sensor co-registration can affect boundary agreement.",
            "One month does not validate three-year trends; JRC reference here ends in 2024.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--month", required=True)
    parser.add_argument("--reference-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare_month(args.archive_root, args.month, args.reference_manifest)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"month": args.month, "scopes": len(result["scopes"]), "ground_truth": False}))


if __name__ == "__main__":
    main()
