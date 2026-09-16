"""Independent reference comparison and predeclared threshold sensitivity grid."""
from __future__ import annotations

from dataclasses import dataclass
from dataclasses import replace, asdict

import numpy as np

from .models import RasterWindow, WaterExtentResult
from .processing import compute_water_extent

THRESHOLD_GRID = (-0.10, -0.05, 0.00, 0.05, 0.10)
ALLOWED_REFERENCES = {"MANUAL_REVIEW", "INDEPENDENT_PRODUCT", "AUTHORITATIVE_POLYGON"}


@dataclass(frozen=True)
class ReferenceValidation:
    source_id: str
    source_kind: str
    alignment_method: str
    evaluated_pixels: int
    precision: float | None
    recall: float | None
    f1: float | None
    iou: float | None
    area_absolute_error_m2: float
    area_relative_error: float | None
    reference_area_m2: float
    prediction_area_m2: float


def align_reference_mask(reference: np.ndarray, *, source_transform, source_crs: str,
                         target_transform, target_crs: str, target_shape: tuple[int, int]) -> np.ndarray:
    """Nearest-neighbour only; caller must preserve independent reference provenance."""
    try:
        from rasterio.enums import Resampling
        from rasterio.warp import reproject
        from rasterio.transform import Affine
    except ImportError as exc:
        raise RuntimeError("RASTERIO_REQUIRED_FOR_REFERENCE_ALIGNMENT") from exc
    target = np.zeros(target_shape, dtype="uint8")
    reproject(np.asarray(reference, dtype="uint8"), target,
              src_transform=Affine(*source_transform), src_crs=source_crs,
              dst_transform=Affine(*target_transform), dst_crs=target_crs,
              resampling=Resampling.nearest, src_nodata=255, dst_nodata=255)
    return target


def reference_metrics(result: WaterExtentResult, reference_mask: np.ndarray, *,
                      source_id: str, source_kind: str,
                      alignment_method: str = "same_grid",
                      reference_area_m2: float | None = None) -> ReferenceValidation:
    if source_kind not in ALLOWED_REFERENCES or not source_id.strip():
        raise ValueError("INDEPENDENT_REFERENCE_REQUIRED")
    ref = np.asarray(reference_mask)
    if ref.shape != result.water_mask.shape or not np.isin(ref, [0, 1, 255]).all():
        raise ValueError("REFERENCE_GRID_OR_VALUES_INVALID")
    valid = result.valid_mask & (ref != 255)
    if np.any(result.valid_mask & (ref == 255)):
        raise ValueError("REFERENCE_INCOMPLETE_FOR_AREA")
    pred = result.water_mask & valid
    truth = (ref == 1) & valid
    tp = int((pred & truth).sum())
    fp = int((pred & ~truth).sum())
    fn = int((~pred & truth).sum())
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    iou = tp / (tp + fp + fn) if tp + fp + fn else None
    if reference_area_m2 is None:
        # Pixel approximation is only valid for equal-area local grids; do not
        # pretend it is a geodesic reference area.
        raise ValueError("INDEPENDENT_REFERENCE_AREA_REQUIRED")
    absolute = abs(result.area_m2 - reference_area_m2)
    relative = absolute / reference_area_m2 if reference_area_m2 else None
    return ReferenceValidation(source_id, source_kind, alignment_method, int(valid.sum()),
                               precision, recall, f1, iou, absolute, relative,
                               reference_area_m2, result.area_m2)


def threshold_sensitivity(window: RasterWindow, aoi: dict, reference_mask: np.ndarray, *,
                          source_id: str, source_kind: str,
                          reference_area_m2: float,
                          thresholds: tuple[float, ...] = THRESHOLD_GRID) -> list[dict]:
    if tuple(thresholds) != THRESHOLD_GRID:
        raise ValueError("PREDECLARED_THRESHOLD_GRID_REQUIRED")
    rows = []
    for threshold in THRESHOLD_GRID:
        result = compute_water_extent(window, aoi, threshold=threshold)
        metrics = reference_metrics(result, reference_mask, source_id=source_id,
                                    source_kind=source_kind, reference_area_m2=reference_area_m2)
        rows.append({"threshold": threshold, "f1": metrics.f1, "iou": metrics.iou,
                     "area_absolute_error_m2": metrics.area_absolute_error_m2,
                     "area_relative_error": metrics.area_relative_error})
    return rows


def attach_reference_validation(result: WaterExtentResult, validation: ReferenceValidation) -> WaterExtentResult:
    return replace(result, reference_validation_status="REFERENCE_EVALUATED",
                   validation_metrics={key: value for key, value in asdict(validation).items()
                                       if key in {"evaluated_pixels", "precision", "recall", "f1", "iou",
                                                  "area_absolute_error_m2", "area_relative_error"}})
