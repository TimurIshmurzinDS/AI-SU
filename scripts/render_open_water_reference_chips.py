"""Create dated, class-blind Sentinel-2 RGB chips for accuracy interpreters."""
from __future__ import annotations

import argparse
import csv
from contextlib import ExitStack
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import Window
from PIL import Image, ImageDraw

from backend.eo import archive_jobs as jobs
from scripts.compare_jrc_open_water import sha256
from scripts.prepare_open_water_accuracy_pilot import attach_selected_scene_metadata

CHIP_SIZE = 61  # 610 m at Sentinel-2 visible-band 10 m sampling.
DISPLAY_SCALE = 8
REFLECTANCE_MAX = 0.30
MAX_CHIP_BYTES = 1_000_000
MAX_TOTAL_BYTES = 64_000_000
GDAL_CACHE_LIMIT_BYTES = 64_000_000
ALLOWED_COG_HOST = "sentinel-cogs.s3.us-west-2.amazonaws.com"


def _reference_rasterio_env() -> rasterio.Env:
    # Rasterio's Env treats GDAL_CACHEMAX as bytes (unlike GDAL config files/CLI).
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT=60,
                        GDAL_HTTP_CONNECTTIMEOUT=15, GDAL_HTTP_MAX_RETRY=1,
                        CPL_VSIL_CURL_CHUNK_SIZE=65536, GDAL_NUM_THREADS="1",
                        GDAL_CACHEMAX=GDAL_CACHE_LIMIT_BYTES)


def _asset_href(asset: dict) -> str:
    href = str(asset.get("href") or "")
    local_path = Path(href)
    if local_path.is_file():
        return str(local_path.resolve())
    parsed = urlparse(href)
    if parsed.scheme == "file":
        path = Path(parsed.path if parsed.scheme == "file" else href)
        if not path.is_file():
            raise ValueError("REFERENCE_IMAGE_LOCAL_ASSET_NOT_FOUND")
        return str(path)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_COG_HOST:
        raise ValueError("REFERENCE_IMAGE_ASSET_HOST_NOT_ALLOWED")
    return href


def _calibration(scene: dict, asset: dict) -> tuple[float, float, int | None]:
    bands = asset.get("raster:bands") or []
    if len(bands) != 1:
        raise ValueError("REFERENCE_IMAGE_BAND_CALIBRATION_MISSING")
    band = bands[0]
    scale, offset = float(band.get("scale")), float(band.get("offset", 0))
    nodata = band.get("nodata")
    properties = (scene.get("raw_metadata") or {}).get("properties") or {}
    if properties.get("earthsearch:boa_offset_applied") is True:
        if not math.isclose(scale, .0001, abs_tol=1e-12) or not math.isclose(offset, -.1, abs_tol=1e-12):
            raise ValueError("REFERENCE_IMAGE_EARTHSEARCH_CALIBRATION_UNEXPECTED")
        offset = 0.0
    if not math.isfinite(scale) or scale <= 0 or not math.isfinite(offset) or abs(offset) > 1:
        raise ValueError("REFERENCE_IMAGE_BAND_CALIBRATION_INVALID")
    if nodata is not None:
        nodata = int(nodata)
    return scale, offset, nodata


def _to_display_rgb(bands: list[np.ma.MaskedArray], calibrations: list[tuple[float, float, int | None]]) -> np.ndarray:
    calibrated = []
    invalid = np.zeros(bands[0].shape, dtype=bool)
    for values, (scale, offset, nodata) in zip(bands, calibrations):
        raw = np.asarray(values.data, dtype=np.float32)
        mask = np.ma.getmaskarray(values) | ~np.isfinite(raw)
        if nodata is not None:
            mask |= raw == nodata
        invalid |= mask
        reflectance = np.clip(raw * scale + offset, 0, REFLECTANCE_MAX) / REFLECTANCE_MAX
        calibrated.append(np.rint(np.power(reflectance, 1 / 2.2) * 255).astype(np.uint8))
    rgb = np.stack(calibrated, axis=-1)
    rgb[invalid] = (96, 96, 96)
    return rgb


def _draw_center_marker(rgb: np.ndarray) -> Image.Image:
    image = Image.fromarray(rgb)
    draw = ImageDraw.Draw(image)
    center = CHIP_SIZE // 2
    draw.ellipse((center - 5, center - 5, center + 5, center + 5), outline=(0, 0, 0), width=2)
    draw.ellipse((center - 4, center - 4, center + 4, center + 4), outline=(255, 255, 255), width=1)
    return image.resize((CHIP_SIZE * DISPLAY_SCALE, CHIP_SIZE * DISPLAY_SCALE), Image.Resampling.NEAREST)


def _scene_assets(scene: dict) -> dict:
    assets = (scene.get("raw_metadata") or {}).get("assets") or scene.get("assets") or {}
    if not {"red", "green", "blue"} <= assets.keys():
        raise ValueError("REFERENCE_IMAGE_RGB_ASSETS_MISSING")
    return {band: assets[band] for band in ("red", "green", "blue")}


def _read_scene_chips(scene: dict, rows: list[dict]) -> dict[str, tuple[Image.Image, dict]]:
    assets = _scene_assets(scene)
    with _reference_rasterio_env():
        with ExitStack() as stack:
            sources = [stack.enter_context(rasterio.open(_asset_href(assets[band])))
                       for band in ("red", "green", "blue")]
            reference = sources[0]
            if any(ds.count < 1 or ds.crs != reference.crs or ds.transform != reference.transform
                   or ds.width != reference.width or ds.height != reference.height for ds in sources[1:]):
                raise ValueError("REFERENCE_IMAGE_RGB_GRID_MISMATCH")
            forward = Transformer.from_crs("EPSG:4326", reference.crs, always_xy=True)
            calibrations = [_calibration(scene, assets[band]) for band in ("red", "green", "blue")]
            rendered = {}
            for row in rows:
                x, y = forward.transform(float(row["longitude"]), float(row["latitude"]))
                center_row, center_col = reference.index(x, y)
                start = CHIP_SIZE // 2
                left, top = max(0, center_col - start), max(0, center_row - start)
                right = min(reference.width, center_col + start + 1)
                bottom = min(reference.height, center_row + start + 1)
                if left >= right or top >= bottom:
                    raise ValueError("REFERENCE_IMAGE_SAMPLE_OUTSIDE_SOURCE_ASSET")
                arrays = []
                for source in sources:
                    values = source.read(1, window=Window(left, top, right - left, bottom - top), masked=True)
                    padded = np.ma.masked_all((CHIP_SIZE, CHIP_SIZE), dtype=values.dtype)
                    row_start, col_start = top - (center_row - start), left - (center_col - start)
                    padded[row_start:row_start + values.shape[0], col_start:col_start + values.shape[1]] = values
                    arrays.append(padded)
                image = _draw_center_marker(_to_display_rgb(arrays, calibrations))
                provenance = {"red_href": _asset_href(assets["red"]),
                              "green_href": _asset_href(assets["green"]),
                              "blue_href": _asset_href(assets["blue"]),
                              "metadata_sha256": scene.get("metadata_sha256")}
                rendered[row["sample_id"]] = (image, provenance)
    return rendered


def render_pilot_imagery(job: Path, pilot: Path, output: Path, *, max_total_bytes: int = MAX_TOTAL_BYTES) -> dict:
    job = Path(job).resolve(strict=True)
    pilot = Path(pilot).resolve(strict=True)
    output = Path(output).resolve()
    if output.is_relative_to(job) or output.exists() or not 0 < max_total_bytes <= MAX_TOTAL_BYTES:
        raise ValueError("REFERENCE_IMAGE_OUTPUT_PATH_OR_BUDGET_INVALID")
    pilot_meta = json.loads((pilot / "pilot.json").read_text(encoding="utf-8"))
    if pilot_meta.get("status") != "AWAITING_INDEPENDENT_LABELS" or pilot_meta.get("scientific_validation") != "COMPUTED_UNVALIDATED":
        raise ValueError("REFERENCE_IMAGE_PILOT_STATE_INVALID")
    plan = jobs._load(job / "plan.json")
    if plan.get("provenance", {}).get("scope") != pilot_meta.get("scope") or job.name != pilot_meta.get("job_id"):
        raise ValueError("REFERENCE_IMAGE_PILOT_ARCHIVE_MISMATCH")
    month = pilot_meta["month"]
    catalogue = jobs._load(job / "months" / month / "catalogue.json")
    scene_by_id = {item.get("scene_id"): item for item in catalogue.get("scenes", [])}
    labels = {}
    with (pilot / "blind-labels.csv").open(encoding="utf-8-sig", newline="") as stream:
        labels = {row["sample_id"]: row for row in csv.DictReader(stream)}
    if not labels:
        raise ValueError("REFERENCE_IMAGE_BLIND_LABELS_EMPTY")
    internal_rows = []
    with (pilot / "internal-sample-map.csv").open(encoding="utf-8-sig", newline="") as stream:
        internal_rows = list(csv.DictReader(stream))
    if {row["sample_id"] for row in internal_rows} != set(labels):
        raise ValueError("REFERENCE_IMAGE_PILOT_POINT_SET_MISMATCH")
    tile_sources = {}
    for tile in plan["grid"]["tiles"]:
        checkpoint = jobs._checkpoint(job, month, tile)
        if checkpoint is None:
            raise ValueError("REFERENCE_IMAGE_SOURCE_CHECKPOINT_MISSING")
        tile_sources[tile["tile_id"]] = checkpoint.get("sources", [])
    attach_selected_scene_metadata(internal_rows, job, month, plan["grid"]["tiles"], tile_sources)
    for row in internal_rows:
        labels[row["sample_id"]].update({key: row.get(key) for key in (
            "image_scene_id", "image_acquisition_datetime", "image_source_state")})

    output.mkdir(parents=True)
    reviewer_dir = output / "reviewer_package"
    reviewer_dir.mkdir()
    internal_dir = output / "internal"
    internal_dir.mkdir()
    image_dir = reviewer_dir / "images"
    image_dir.mkdir()
    index_rows, byte_count = [], 0
    image_files = {}
    grouped = {}
    for sample_id, label in sorted(labels.items()):
        scene_id = label.get("image_scene_id")
        if not scene_by_id.get(scene_id):
            index_rows.append({"sample_id": sample_id, "source_state": label.get("image_source_state"),
                               "scene_id": scene_id or "", "acquisition_datetime": label.get("image_acquisition_datetime") or "",
                               "image_file": "", "image_status": "NO_DATED_SCENE_AVAILABLE"})
            continue
        grouped.setdefault(scene_id, []).append(label)
    for scene_id, rows in sorted(grouped.items()):
        scene = scene_by_id[scene_id]
        if any(scene.get("acquisition_datetime") != row.get("image_acquisition_datetime") for row in rows):
            raise ValueError("REFERENCE_IMAGE_SCENE_DATE_MISMATCH")
        rendered = _read_scene_chips(scene, rows)
        for label in rows:
            sample_id = label["sample_id"]
            image, provenance = rendered[sample_id]
            target = image_dir / f"{sample_id}.png"
            buffer = BytesIO()
            image.save(buffer, format="PNG", optimize=True)
            encoded = buffer.getvalue()
            size = len(encoded)
            if size > MAX_CHIP_BYTES or byte_count + size > max_total_bytes:
                raise ValueError("REFERENCE_IMAGE_OUTPUT_BUDGET_EXCEEDED")
            with target.open("xb") as stream:
                stream.write(encoded)
            byte_count += size
            image_files[sample_id] = f"images/{target.name}"
            index_rows.append({"sample_id": sample_id, "source_state": label["image_source_state"],
                               "scene_id": scene_id, "acquisition_datetime": label["image_acquisition_datetime"],
                               "image_file": f"reviewer_package/images/{target.name}", "image_status": "READY",
                               "image_gsd_m": 10, "native_chip_pixels": CHIP_SIZE,
                               **provenance})

    index_path = internal_dir / "imagery-index.csv"
    columns = ["sample_id", "source_state", "scene_id", "acquisition_datetime", "image_file",
               "image_status", "image_gsd_m", "native_chip_pixels", "red_href", "green_href", "blue_href",
               "metadata_sha256"]
    with index_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: row.get(key, "") for key in columns} for row in index_rows)
    labeler_path = reviewer_dir / "labeler-sheet.csv"
    labeler_columns = ["sample_id", "job_id", "month", "aoi_sha256", "longitude", "latitude",
                       "image_file", "image_scene_id", "image_acquisition_datetime",
                       "reference_label", "source_id", "reference_date", "reviewer", "confidence",
                       "interpretation_method"]
    with labeler_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=labeler_columns)
        writer.writeheader()
        for sample_id, row in sorted(labels.items()):
            writer.writerow({**{key: row.get(key, "") or "" for key in labeler_columns},
                             "image_file": image_files.get(sample_id, "")})
    reviewer_instructions = """# Слепая интерпретация датированных RGB-фрагментов

Эта папка (`reviewer_package`) — единственная часть, передаваемая интерпретатору. Откройте `labeler-sheet.csv`; `image_file` указывает PNG в `images/`. Кольцо отмечает координату выборочной точки; исходный пиксель Sentinel‑2 соответствует 10 м, фрагмент 61×61 (около 610×610 м) увеличен ближайшим соседом без сглаживания. Цвета — RGB bands 4/3/2 с фиксированным преобразованием отражения 0–0,30; это визуализация, не классификация.

Сцена и дата нужны для источниковой атрибуции изображения. Они не сообщают класс точки. Серые области — nodata/вне растра. Если вода/суша в центре неразличима из-за облака, льда, тени или смешанного пикселя, укажите `UNAVAILABLE` или `AMBIGUOUS`, а не угадывайте.

Не открывайте внутренние карты/страты/маски/JRC до сдачи слепой разметки. Заполняйте только `reference_label`, `source_id`, `reference_date`, `reviewer`, `confidence` и `interpretation_method`. Помните: для большинства точек фрагмент получен с того же сенсора и той же сцены, что и алгоритмический продукт. Поэтому такая разметка независима по интерпретатору, но не является сенсорно независимым эталоном.

Статус до проверенной разметки остаётся `COMPUTED_UNVALIDATED`. PNG сами по себе не являются эталонными метками и не устанавливают accuracy.
"""
    (reviewer_dir / "README_RU.md").write_text(reviewer_instructions, encoding="utf-8")
    internal_instructions = """# Внутренняя часть reference-пакета — НЕ ПЕРЕДАВАТЬ РАЗМЕТЧИКУ

`imagery-index.csv` содержит внутреннее соответствие источника: `EXACT_COMPOSITE_INPUT_SCENE` раскрывает пиксели, для которых классификатор выбрал входную сцену; `REFERENCE_ONLY_FALLBACK_SCENE` указывает, что классификационного source pixel не было и для просмотра выбран кадр по правилу каталога. Это состояние косвенно раскрывает отсутствие наблюдения/класс UNKNOWN. В слепую выдачу входит только папка `reviewer_package/`; данный индекс, манифест, внутренний sample map и маски остаются у владельца оценки.
"""
    (internal_dir / "README_INTERNAL_RU.md").write_text(internal_instructions, encoding="utf-8")
    status = "READY_FOR_INDEPENDENT_INTERPRETATION" if all(r["image_status"] == "READY" for r in index_rows) else "PARTIAL_REFERENCE_IMAGERY"
    manifest = {"schema": "open-water-reference-imagery/v1", "status": status,
                "scientific_validation": "COMPUTED_UNVALIDATED", "job_id": job.name, "month": month,
                "plan_sha256": sha256(job / "plan.json"),
                "pilot_metadata_sha256": sha256(pilot / "pilot.json"),
                "blind_template_sha256": sha256(pilot / "blind-labels.csv"),
                "source_catalogue_sha256": sha256(job / "months" / month / "catalogue.json"),
                "scope": pilot_meta["scope"], "sample_count": len(labels),
                "chip_count": sum(r["image_status"] == "READY" for r in index_rows),
                "source_states": {state: sum(r["source_state"] == state for r in index_rows)
                                  for state in sorted({r["source_state"] for r in index_rows})},
                "native_chip_pixels": CHIP_SIZE, "display_nearest_neighbor_factor": DISPLAY_SCALE,
                "display_reflectance_max": REFLECTANCE_MAX, "total_png_bytes": byte_count,
                "total_png_sha256": hashlib.sha256(b"".join(
                    (image_dir / f"{row['sample_id']}.png").read_bytes()
                    for row in index_rows if row["image_status"] == "READY")).hexdigest(),
                "index_sha256": sha256(index_path), "labeler_sheet_sha256": sha256(labeler_path),
                "reviewer_package": "reviewer_package/ (safe handoff subset)",
                "limitations": [
                    "Reference chips are a visual labeling aid, not ground-truth labels.",
                    "Same-sensor imagery is not sensor-independent validation.",
                    "Fallback scenes are not classifier inputs and may be temporally different within the month.",
                    "Cloud, ice, shadow, vegetation and mixed pixels require an unavailable/ambiguous label."]}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(render_pilot_imagery(args.job, args.pilot, args.output), indent=2))


if __name__ == "__main__":
    main()
