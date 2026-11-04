"""Prepare May 2024 probability pilot and separate blind interpretation sheets."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import random

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.windows import Window
from rasterio.features import shapes
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

from backend.eo import archive_jobs as jobs
from backend.eo.accuracy_sampling import build_strata, sample_strata, DESIGN
from scripts.compare_jrc_open_water import sha256


def write_blind_sheet(rows, target):
    columns = ["sample_id", "job_id", "month", "aoi_sha256", "longitude", "latitude",
               "image_scene_id", "image_acquisition_datetime",
               "reference_label", "source_id", "reference_date", "reviewer", "confidence",
               "interpretation_method"]
    seed = hashlib.sha256(f"{rows[0]['job_id']}|{rows[0]['month']}|blind-shuffle-v1".encode()).digest()
    shuffled = list(rows)
    random.Random(int.from_bytes(seed, "big")).shuffle(shuffled)
    with target.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: row.get(key) for key in columns} for row in shuffled)


def attach_selected_scene_metadata(rows, job, month, tiles, tile_sources):
    """Attach only the dated input image used at each point, never its class/stratum."""
    grouped = {tile["tile_id"]: [] for tile in tiles}
    geometries = {tile["tile_id"]: shape(tile["geometry_projected"]) for tile in tiles}
    for row in rows:
        point = Point(float(row["x"]), float(row["y"]))
        candidates = [tile for tile in tiles if geometries[tile["tile_id"]].covers(point)]
        if len(candidates) != 1:
            raise ValueError("PILOT_SAMPLE_TILE_ASSIGNMENT_NOT_UNIQUE")
        grouped[candidates[0]["tile_id"]].append(row)

    for tile in tiles:
        assigned = grouped[tile["tile_id"]]
        if not assigned:
            continue
        raster_path = job / "months" / month / f"{tile['tile_id']}.tif"
        source_lookup = {int(source["source_index"]): source for source in tile_sources[tile["tile_id"]]}
        if len(source_lookup) != len(tile_sources[tile["tile_id"]]):
            raise ValueError("PILOT_SOURCE_INDEX_NOT_UNIQUE")
        with rasterio.open(raster_path) as raster:
            for row in assigned:
                pixel_row, pixel_col = raster.index(float(row["x"]), float(row["y"]))
                if not (0 <= pixel_row < raster.height and 0 <= pixel_col < raster.width):
                    raise ValueError("PILOT_SAMPLE_OUTSIDE_TILE_RASTER")
                source_index = int(raster.read(2, window=Window(pixel_col, pixel_row, 1, 1))[0, 0])
                if source_index == 0:
                    row["image_scene_id"] = None
                    row["image_acquisition_datetime"] = None
                    row["image_source_state"] = "NO_SELECTED_IMAGE_FOR_COMPOSITE_PIXEL"
                    continue
                source = source_lookup.get(source_index)
                if source is None or not source.get("scene_id") or not source.get("acquisition_datetime"):
                    raise ValueError("PILOT_SOURCE_INDEX_HAS_NO_PROVENANCE")
                row["image_scene_id"] = source["scene_id"]
                row["image_acquisition_datetime"] = source["acquisition_datetime"]
                row["image_source_state"] = "EXACT_COMPOSITE_INPUT_SCENE"

    catalogue = jobs._load(job / "months" / month / "catalogue.json")
    for row in rows:
        if row.get("image_scene_id"):
            continue
        point = Point(float(row["longitude"]), float(row["latitude"]))
        candidates = [scene for scene in catalogue.get("scenes", [])
                      if scene.get("geometry") and shape(scene["geometry"]).covers(point)]
        if not candidates:
            row["image_scene_id"] = None
            row["image_acquisition_datetime"] = None
            row["image_source_state"] = "NO_SCENE_COVERS_SAMPLE"
            continue
        def rank(scene):
            cloud = scene.get("cloud_cover")
            return (float(cloud) if isinstance(cloud, (int, float)) and np.isfinite(cloud) else 101,
                    str(scene.get("acquisition_datetime") or ""), str(scene.get("scene_id") or ""))
        scene = min(candidates, key=rank)
        if not scene.get("scene_id") or not scene.get("acquisition_datetime"):
            raise ValueError("PILOT_FALLBACK_SCENE_HAS_NO_PROVENANCE")
        row["image_scene_id"] = scene["scene_id"]
        row["image_acquisition_datetime"] = scene["acquisition_datetime"]
        row["image_source_state"] = "REFERENCE_ONLY_FALLBACK_SCENE"


def prepare_pilot(job: Path, output: Path, month="2024-05"):
    job, output = job.resolve(strict=True), output.resolve()
    if output.is_relative_to(job) or output.is_relative_to(job.parent):
        raise ValueError("PILOT_MUST_NOT_WRITE_IN_SOURCE_ARCHIVE")
    if output.exists():
        raise FileExistsError("Pilot is immutable; select a new output folder")
    if month != "2024-05":
        raise ValueError("PREREGISTERED_PILOT_MONTH_REQUIRED")
    plan = jobs._load(job / "plan.json")
    summary = jobs.load_month_result(job, month, verify_masks=True)
    class_polygons = {1: [], 2: []}
    aois, tile_hashes = [], []
    tile_sources = {}
    for tile in plan["grid"]["tiles"]:
        checkpoint = jobs._checkpoint(job, month, tile)
        if tile["crs"] != "EPSG:6933" or checkpoint is None:
            raise ValueError("PILOT_INVALID_GRID_OR_CHECKPOINT")
        tile_sources[tile["tile_id"]] = checkpoint.get("sources", [])
        aoi = shape(tile["geometry_projected"])
        aois.append(aoi)
        source = job / "months" / month / f"{tile['tile_id']}.tif"
        tile_hashes.append({"tile_id": tile["tile_id"], "sha256": sha256(source)})
        with rasterio.open(source) as raster:
            if (raster.count != 2 or raster.dtypes != ("uint16", "uint16")
                    or str(raster.crs) != tile["crs"]
                    or (raster.height, raster.width) != (tile["height"], tile["width"])
                    or list(raster.transform)[:6] != tile["transform"]):
                raise ValueError("PILOT_RASTER_GRID_MISMATCH")
            classes = raster.read(1)
            if not np.isin(classes, [0, 1, 2, 255]).all():
                raise ValueError("PILOT_INVALID_CLASS")
            for geometry, value in shapes(classes, transform=raster.transform):
                polygon = shape(geometry).intersection(aoi)
                if value == 255 and polygon.area > max(1e-5, aoi.area * 1e-12):
                    raise ValueError("PILOT_OUTSIDE_CLASS_INSIDE_AOI")
                if value in class_polygons and polygon.area > 0:
                    class_polygons[int(value)].append(polygon)
    aoi = unary_union(aois)
    strata = build_strata(aoi, unary_union(class_polygons[2]), unary_union(class_polygons[1]))
    rows = sample_strata(strata, job_id=job.name, month=month,
                         aoi_sha256=plan["grid"]["geometry_sha256"])
    backwards = Transformer.from_crs("EPSG:6933", "EPSG:4326", always_xy=True)
    features = []
    for row in rows:
        row["longitude"], row["latitude"] = backwards.transform(row["x"], row["y"])
    attach_selected_scene_metadata(rows, job, month, plan["grid"]["tiles"], tile_sources)
    for row in rows:
        features.append({"type": "Feature", "geometry": {"type": "Point",
                         "coordinates": [row["longitude"], row["latitude"]]}, "properties": row})
    result = {"schema": "open-water-accuracy-pilot/v1", "status": "AWAITING_INDEPENDENT_LABELS",
              "scientific_validation": "COMPUTED_UNVALIDATED", "job_id": job.name,
              "scope": plan["provenance"]["scope"], "month": month,
              "design": DESIGN, "edge_band_m": 60, "point_count": len(rows),
              "point_id_version": "coordinate-point-id/v1", "blind_order_version": "blind-shuffle/v1",
              "aoi_sha256": plan["grid"]["geometry_sha256"], "aoi_area_km2": aoi.area / 1e6,
              "strata_area_km2": {k: v.area / 1e6 for k, v in strata.items()},
              "plan_sha256": sha256(job / "plan.json"), "tiles": tile_hashes,
              "source_scenes": summary.get("sources", []),
              "limitations": ["Analytical AOI, not an official ministry delta boundary.",
                  "No reference labels assigned. JRC is not a gold-label source.",
                  "Pilot May 2024 only; not validation of the entire time series.",
                  "Independent interpretation does not establish sensor independence."]}
    output.mkdir(parents=True)
    (output / "pilot.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (output / "control-points.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": features}, indent=2) + "\n", encoding="utf-8")
    (output / "strata-epsg6933.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:6933"}},
        "features": [{"type": "Feature", "geometry": mapping(g), "properties": {
            "stratum": name, "area_km2": g.area / 1e6}} for name, g in strata.items()]}) + "\n", encoding="utf-8")
    with (output / "internal-sample-map.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    write_blind_sheet(rows, output / "blind-labels.csv")
    print(json.dumps({"pilot": job.name, "points": len(rows), "status": result["status"]}), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    for job in sorted(args.archive_root.glob("open-s2-*")):
        prepare_pilot(job, args.output / job.name)


if __name__ == "__main__":
    main()
