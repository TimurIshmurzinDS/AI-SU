"""Arithmetic support of an area estimate, never a classification-accuracy score.

Bounds account only for unobserved AOI, assuming the observed classification.
They do not bound misclassification, AOI error, or time-composite effects.
"""
from __future__ import annotations

import math


def measurement_support(summary: dict) -> dict:
    result = {
        'state':'INSUFFICIENT_EVIDENCE','aoi_area_km2':None,'known_water_area_km2':None,
        'unobserved_area_km2':None,'valid_aoi_fraction':None,'water_area_bounds_km2':None,
        'unknown_to_known_water_percent':None,'classification_accuracy_percent':None,
        'bounds_are_statistical_confidence_interval':False,
        'limitations':['VALID_AOI_COVERAGE_IS_NOT_CLASSIFICATION_ACCURACY',
                      'BOUNDS_ACCOUNT_FOR_UNKNOWN_PIXELS_NOT_CLASSIFICATION_OR_AOI_ERROR',
                      'TEMPORAL_COMPOSITE_NOT_SINGLE_DATE'],
    }
    names = ('aoi_area_km2','water_area_km2','unknown_area_km2','valid_pixel_fraction')
    if any(summary.get(key) is None for key in names): return result
    values = []
    for key in names:
        raw = summary[key]
        if isinstance(raw,bool) or not isinstance(raw,(int,float)) or not math.isfinite(raw):
            return result|{'state':'INCONSISTENT_EVIDENCE'}
        values.append(float(raw))
    aoi,water,unknown,fraction = values
    # Numerical tolerance only; not a scientific accuracy threshold.
    tolerance = max(1e-8,abs(aoi)*1e-8)
    if (aoi <= 0 or water < 0 or unknown < 0 or unknown > aoi+tolerance
            or water > aoi-unknown+tolerance or not 0 <= fraction <= 1
            or abs(fraction-(aoi-unknown)/aoi) > 1e-7):
        return result|{'state':'INCONSISTENT_EVIDENCE'}
    return result|{
        'state':'CONSISTENT_UNVALIDATED','aoi_area_km2':aoi,'known_water_area_km2':water,
        'unobserved_area_km2':unknown,'valid_aoi_fraction':fraction,
        'water_area_bounds_km2':[water,min(aoi,water+unknown)],
        'unknown_to_known_water_percent':unknown/water*100 if water > 0 else None,
    }
