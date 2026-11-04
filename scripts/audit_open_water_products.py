"""Recompute published water areas by vector intersection, not pixel weights.

This is a numerical/provenance audit, never external scientific validation.
Run from the repository root with ``python -m scripts.audit_open_water_products``.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import rasterio
import numpy as np
from rasterio.features import shapes
from shapely.geometry import shape

from backend.eo.archive_jobs import load_month_result, load_published_result, _checkpoint


def audit_archive(root: Path) -> dict:
    root = Path(root).resolve(strict=True)
    checks, missing = [], []
    expected = 0
    jobs = sorted(path for path in root.glob("open-s2-*") if path.is_dir())
    if not jobs:
        raise ValueError("ARCHIVE_AUDIT_NO_JOBS")
    for job in jobs:
        plan = json.loads((job / "plan.json").read_text(encoding="utf-8"))
        tiles = {tile["tile_id"]: tile for tile in plan["grid"]["tiles"]}
        if plan["grid"]["crs"] != "EPSG:6933" or any(tile["crs"] != "EPSG:6933" for tile in tiles.values()):
            raise ValueError("ARCHIVE_AUDIT_UNSUPPORTED_EQUAL_AREA_GRID")
        final_rows = {}
        if (job / "publication.json").exists() or (job / "result.json").exists():
            publication = load_published_result(job, verify_masks=True)
            final_rows = {row["month"]: row for row in publication["monthly"]}
        expected += len(plan["months"])
        for month in plan["months"]:
            if not (job / "months" / month / "result.json").is_file():
                missing.append({"job_id": job.name, "month": month})
                continue
            summary = load_month_result(job, month)  # Verify plan and every mask checksum first.
            area_m2, unknown_m2, valid_m2, aoi_m2 = 0., 0., 0., 0.
            for item in summary["target_mask_tiles"]:
                tile = tiles[item["tile_id"]]
                aoi = shape(tile["geometry_projected"])
                aoi_m2 += aoi.area
                with rasterio.open(job / item["relative_path"]) as raster:
                    if raster.count != 1 or raster.dtypes != ("uint8",):
                        raise ValueError("ARCHIVE_AUDIT_MASK_FORMAT_INVALID")
                    if str(raster.crs) != tile["crs"]:
                        raise ValueError("ARCHIVE_AUDIT_RASTER_CRS_MISMATCH")
                    if (raster.height, raster.width) != (tile["height"], tile["width"]):
                        raise ValueError("ARCHIVE_AUDIT_RASTER_SHAPE_MISMATCH")
                    if list(raster.transform)[:6] != tile["transform"]:
                        raise ValueError("ARCHIVE_AUDIT_RASTER_TRANSFORM_MISMATCH")
                    values = raster.read(1)
                    if not np.isin(values, [0, 1, 255]).all():
                        raise ValueError("ARCHIVE_AUDIT_MASK_CLASS_INVALID")
                    for geometry, _ in shapes(values, mask=values == 1, transform=raster.transform):
                        area_m2 += shape(geometry).intersection(aoi).area
                    mask_values = values
                # Target masks intentionally mark only associated water. Unknown
                # pixels are retained in the separate source classification band.
                if _checkpoint(job, month, tile) is None:
                    raise ValueError("ARCHIVE_AUDIT_CLASSIFICATION_CHECKSUM_MISMATCH")
                with rasterio.open(job / "months" / month / f"{tile['tile_id']}.tif") as raster:
                    if (raster.count != 2 or raster.dtypes != ("uint16", "uint16")
                            or str(raster.crs) != tile["crs"]
                            or (raster.height, raster.width) != (tile["height"], tile["width"])
                            or list(raster.transform)[:6] != tile["transform"]):
                        raise ValueError("ARCHIVE_AUDIT_CLASSIFICATION_GRID_INVALID")
                    classification = raster.read(1)
                    if (not np.isin(classification, [0, 1, 2, 255]).all()
                            or np.any((mask_values == 1) & (classification != 2))):
                        raise ValueError("ARCHIVE_AUDIT_CLASSIFICATION_VALUES_INVALID")
                    for geometry, value in shapes(classification, transform=raster.transform):
                        intersection_area = shape(geometry).intersection(aoi).area
                        if value == 0:
                            unknown_m2 += intersection_area
                        elif value in (1, 2):
                            valid_m2 += intersection_area
                        elif intersection_area > max(1e-5, aoi.area * 1e-12):
                            raise ValueError("ARCHIVE_AUDIT_OUTSIDE_CLASS_INTERSECTS_AOI")
            actual = area_m2 / 1_000_000
            unknown = unknown_m2 / 1_000_000
            valid_fraction = valid_m2 / aoi_m2 if aoi_m2 else 0.
            published = summary["water_area_lower_km2"]
            if (not isinstance(published, (int, float)) or not math.isfinite(published)
                    or not math.isclose(actual, published, rel_tol=1e-9, abs_tol=1e-6)):
                raise ValueError(f"ARCHIVE_AUDIT_VECTOR_AREA_MISMATCH:{job.name}:{month}")
            for candidate in (summary, final_rows.get(month)):
                if candidate is None:
                    continue
                expected_values = {"water_area_lower_km2": actual, "water_area_km2": actual,
                                   "water_area_upper_km2": actual + unknown, "unknown_area_km2": unknown,
                                   "valid_pixel_fraction": valid_fraction, "aoi_area_km2": aoi_m2 / 1_000_000}
                for field, expected_value in expected_values.items():
                    value = candidate.get(field)
                    if field == "water_area_km2" and value is None:
                        continue  # No valid observation is not a zero measurement.
                    if (not isinstance(value, (int, float)) or not math.isfinite(value)
                            or not math.isclose(expected_value, value, rel_tol=1e-9, abs_tol=1e-6)):
                        raise ValueError(f"ARCHIVE_AUDIT_VECTOR_AREA_MISMATCH:{job.name}:{month}:{field}")
            checks.append({"job_id": job.name, "scope": plan["provenance"].get("scope"),
                           "month": month, "tile_count": len(summary["target_mask_tiles"]),
                           "vector_area_km2": actual, "published_lower_area_km2": published,
                           "vector_unknown_area_km2": unknown, "vector_upper_area_km2": actual + unknown,
                           "vector_valid_fraction": valid_fraction,
                           "absolute_difference_km2": abs(actual - published), "status": "PASS"})
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "verification_state": "PASS" if checks else "NO_DATA",
            "temporal_state": "PARTIAL" if missing else "COMPLETE", "expected_months": expected,
            "checked_months": len(checks), "missing_months": missing, "checks": checks,
            "method": "POLYGONIZED_TARGET_AND_CLASSIFICATION_INTERSECTION_EQUAL_AREA_CRS",
            "audit_version": "2.1",
            "production_pixel_weights_used": False, "scientific_validation": "COMPUTED_UNVALIDATED",
            "limitations": ["Numerical target-water area, unresolved-area bounds and coverage audit, not classification accuracy or statistical confidence intervals.",
                            "All available published months checked; missing months are not interpolated.",
                            "No independent official water-boundary reference supplied."]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, default=Path("AI-For-Energy-parser/storage/eo/full_extent"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="Accept a partial temporal audit without calling it complete.")
    args = parser.parse_args()
    result = audit_archive(args.archive_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "verification_state", "temporal_state", "expected_months", "checked_months")}))
    return 0 if result["verification_state"] == "PASS" and (
        result["temporal_state"] == "COMPLETE" or args.allow_incomplete) else 2


if __name__ == "__main__":
    raise SystemExit(main())
