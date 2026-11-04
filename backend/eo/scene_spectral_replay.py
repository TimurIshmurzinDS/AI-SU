"""Read-only diagnostics for replaying one scene against a saved composite mask."""
from __future__ import annotations

from collections import Counter

import numpy as np


def _same_shape(**arrays):
    shapes = {name: np.asarray(value).shape for name, value in arrays.items()}
    if len(set(shapes.values())) != 1:
        raise ValueError("SCENE_REPLAY_ARRAY_GRID_MISMATCH")


def summarize_scene_pixels(*, archived_classification, source_indices, selected_source_index,
                           green_reflectance, nir_reflectance, swir_reflectance, scl, valid,
                           comparator_2024=None, comparator_2026=None, swir_valid=None) -> dict:
    """Summarize one source scene on an already aligned archived grid.

    Saved classifications are replayed with the fixed NDWI > 0 rule. MNDWI
    results are reported only as same-scene spectral cross-support, never as
    independent truth or a replacement water-area estimate.
    """
    inputs = {
        "archived_classification": archived_classification,
        "source_indices": source_indices,
        "green_reflectance": green_reflectance,
        "nir_reflectance": nir_reflectance,
        "swir_reflectance": swir_reflectance,
        "scl": scl,
        "valid": valid,
    }
    if comparator_2024 is not None:
        inputs["comparator_2024"] = comparator_2024
    if comparator_2026 is not None:
        inputs["comparator_2026"] = comparator_2026
    if swir_valid is not None:
        inputs["swir_valid"] = swir_valid
    _same_shape(**inputs)

    archived = np.asarray(archived_classification)
    indices = np.asarray(source_indices)
    green = np.asarray(green_reflectance, dtype=np.float32)
    nir = np.asarray(nir_reflectance, dtype=np.float32)
    swir = np.asarray(swir_reflectance, dtype=np.float32)
    scl_values = np.asarray(scl)
    reader_valid = np.asarray(valid, dtype=bool)
    reader_swir_valid = reader_valid if swir_valid is None else np.asarray(swir_valid, dtype=bool)
    selected = indices == selected_source_index
    safe_scl = ~np.isin(scl_values, (0, 1, 3, 8, 9, 10, 11))
    green_index, nir_index = np.maximum(green, 0), np.maximum(nir, 0)
    swir_index = np.maximum(swir, 0)
    denominator = green_index + nir_index
    spectral_valid = (reader_valid & np.isfinite(green) & np.isfinite(nir)
                      & (green <= 1.5) & (nir <= 1.5) & (denominator > 0) & safe_scl)
    ndwi = np.zeros(archived.shape, dtype=np.float32)
    np.divide(green_index - nir_index, denominator, out=ndwi, where=spectral_valid)
    ndwi_prediction = np.where(ndwi > 0, 2, 1)
    replay_mismatch = selected & (~spectral_valid | (ndwi_prediction != archived))

    mndwi_denominator = green_index + swir_index
    mndwi = np.zeros(archived.shape, dtype=np.float32)
    np.divide(green_index - swir_index, mndwi_denominator, out=mndwi,
              where=spectral_valid & (mndwi_denominator > 0))
    mndwi_valid = (spectral_valid & reader_swir_valid & np.isfinite(swir) & (swir <= 1.5)
                   & (mndwi_denominator > 0))
    selected_water = selected & (archived == 2)
    mndwi_positive = selected_water & mndwi_valid & (mndwi > 0)
    mndwi_nonpositive = selected_water & mndwi_valid & (mndwi <= 0)
    mndwi_unknown = selected_water & ~mndwi_valid
    selected_water_scl = Counter(int(value) for value in scl_values[selected_water])

    result = {
        "selected_pixels": int(selected.sum()),
        "selected_valid_pixels": int((selected & spectral_valid).sum()),
        "selected_water_pixels": int(selected_water.sum()),
        "ndwi_replayed_water_pixels": int((selected & spectral_valid & (ndwi_prediction == 2)).sum()),
        "ndwi_replay_mismatch_pixels": int(replay_mismatch.sum()),
        "ndwi_water_mndwi_positive_pixels": int(mndwi_positive.sum()),
        "ndwi_water_mndwi_nonpositive_pixels": int(mndwi_nonpositive.sum()),
        "ndwi_water_mndwi_unknown_pixels": int(mndwi_unknown.sum()),
        "selected_water_pixels_by_scl": {str(key): selected_water_scl[key] for key in sorted(selected_water_scl)},
    }

    if comparator_2024 is not None and comparator_2026 is not None:
        dry_both = (np.asarray(comparator_2024) == 1) & (np.asarray(comparator_2026) == 1)
        change = selected_water & dry_both
        result.update({
            "cross_year_water_only_selected_pixels": int(change.sum()),
            "cross_year_water_only_mndwi_positive_pixels": int((change & mndwi_valid & (mndwi > 0)).sum()),
            "cross_year_water_only_mndwi_nonpositive_pixels": int((change & mndwi_valid & (mndwi <= 0)).sum()),
            "cross_year_water_only_mndwi_unknown_pixels": int((change & ~mndwi_valid).sum()),
            "cross_year_water_only_pixels_by_scl": {
                str(int(value)): int(count)
                for value, count in zip(*np.unique(scl_values[change], return_counts=True))
            },
        })
    return result
