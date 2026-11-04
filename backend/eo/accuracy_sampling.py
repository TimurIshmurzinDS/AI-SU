"""Probability pilot and design-specific area estimation; no auto gold labels."""
from __future__ import annotations

from bisect import bisect
from datetime import date
import hashlib
from math import fsum, isfinite, log, sqrt
from numbers import Real
import random
import re

from shapely.geometry import Point, GeometryCollection
from shapely.ops import unary_union

DESIGN = "STRATIFIED_IID_WITH_REPLACEMENT"
SEED_VERSION = "accuracy-pilot-20261023-v1"


def point_id(job_id, month, x, y, index):
    """Identifier does not contain enumerable mapped class or stratum aliases."""
    text = f"{job_id}|{month}|{float(x).hex()}|{float(y).hex()}|{index}|coordinate-point-id-v1"
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def build_strata(aoi, water, dry, edge_m=60):
    """Inputs must already be in equal-area EPSG:6933, in square metres."""
    if (aoi.is_empty or not all(g.is_valid for g in (aoi, water, dry))
            or not isfinite(edge_m) or edge_m <= 0):
        raise ValueError("INVALID_STRATA_GEOMETRY")
    tolerance = max(1e-5, aoi.area * 1e-12)
    if (water.intersection(dry).area > tolerance
            or water.difference(aoi).area > tolerance or dry.difference(aoi).area > tolerance):
        raise ValueError("CLASSES_OVERLAP_OR_LEAVE_AOI")
    water, dry = water.intersection(aoi), dry.intersection(aoi)
    edge = GeometryCollection() if water.is_empty else water.boundary.buffer(edge_m)
    strata = {"UNKNOWN": aoi.difference(unary_union([water, dry])),
              "WATER_EDGE": water.intersection(edge), "WATER_INTERIOR": water.difference(edge),
              "DRY_EDGE": dry.intersection(edge), "DRY_INTERIOR": dry.difference(edge)}
    if abs(fsum(g.area for g in strata.values()) - aoi.area) > tolerance:
        raise ValueError("STRATA_AREA_ACCOUNTING_MISMATCH")
    return strata


def _polygons(geometry):
    if geometry.is_empty:
        return []
    if geometry.geom_type == "Polygon":
        return [geometry] if geometry.area > 0 else []
    if hasattr(geometry, "geoms"):
        return [polygon for part in geometry.geoms for polygon in _polygons(part)]
    return []


def sample_strata(strata, *, job_id, month, aoi_sha256, n=30):
    if (not isinstance(n, int) or isinstance(n, bool) or n < 2
            or not re.fullmatch(r"[a-f0-9]{64}", aoi_sha256)):
        raise ValueError("INVALID_SAMPLING_CONTRACT")
    rows = []
    total = fsum(g.area for g in strata.values())
    if not isfinite(total) or total <= 0:
        raise ValueError("EMPTY_SAMPLING_AREA")
    for name, geometry in sorted(strata.items()):
        if not geometry.is_valid:
            raise ValueError("INVALID_STRATUM_GEOMETRY")
        parts = _polygons(geometry)
        if not parts:
            continue
        cumulative, area = [], 0.
        for part in parts:
            area += part.area
            cumulative.append(area)
        seed_text = f"{job_id}|{month}|{name}|{SEED_VERSION}"
        rng = random.Random(int.from_bytes(hashlib.sha256(seed_text.encode()).digest(), "big"))
        for index in range(n):
            part = parts[min(bisect(cumulative, rng.random() * area), len(parts) - 1)]
            left, bottom, right, top = part.bounds
            for _ in range(100_000):
                point = Point(rng.uniform(left, right), rng.uniform(bottom, top))
                if part.contains(point):
                    break
            else:
                raise ValueError("UNIFORM_REJECTION_SAMPLER_EXHAUSTED")
            sample_id = point_id(job_id, month, point.x, point.y, index)
            rows.append({"sample_id": sample_id, "job_id": job_id, "month": month,
                         "aoi_sha256": aoi_sha256, "stratum": name,
                         "stratum_area_km2": area / 1e6, "stratum_weight": area / total,
                         "stratum_n": n, "design": DESIGN, "seed_version": SEED_VERSION,
                         "x": point.x, "y": point.y, "crs": "EPSG:6933",
                         "reference_label": None, "source_id": None,
                         "reference_date": None, "reviewer": None, "confidence": None,
                         "interpretation_method": None})
    return rows


def estimate_area(strata, *, design, aoi_sha256, expected_aoi_sha256):
    """Statistical helper for already independently adjudicated binary labels.

    0 = dry, 1 = open water (NOT raster encoding 2). This function does not
    certify label provenance. Its pilot output cannot change validation status.
    CI: simultaneous Hoeffding bounds per stratum, union bound alpha=0.05.
    Conservative, distribution-free, nonzero even for unanimous small samples.
    """
    pending = {"status": "AWAITING_INDEPENDENT_LABELS", "area_km2": None,
               "variance_km4": None, "ci95_km2": None, "ground_truth": False}
    if not strata:
        return pending
    positive = []
    for name, item in strata.items():
        area = item["area_km2"]
        if (isinstance(area, bool) or not isinstance(area, Real)
                or not isfinite(area) or area < 0):
            raise ValueError("INVALID_STRATUM_AREA")
        if area > 0:
            positive.append((name, float(area), item.get("labels", [])))
    if (not positive or design != DESIGN or aoi_sha256 != expected_aoi_sha256
            or not re.fullmatch(r"[a-f0-9]{64}", aoi_sha256)):
        return pending
    estimates, variances, lows, highs, warnings = [], [], [], [], []
    for name, area, labels in positive:
        if (len(labels) < 2 or any(type(label) is not int or label not in (0, 1) for label in labels)):
            return pending
        n = len(labels)
        fraction = sum(labels) / n
        estimates.append(area * fraction)
        variances.append(area ** 2 * fraction * (1 - fraction) / (n - 1))
        radius = sqrt(log(2 * len(positive) / .05) / (2 * n))
        lows.append(area * max(0, fraction - radius))
        highs.append(area * min(1, fraction + radius))
        if fraction in (0, 1):
            warnings.append(f"{name}: unanimous pilot labels do not establish zero error")
        if n < 30:
            warnings.append(f"{name}: small pilot sample n={n}")
    return {"status": "PILOT_ESTIMATE_ONLY", "area_km2": fsum(estimates),
            "variance_km4": fsum(variances), "ci95_km2": [fsum(lows), fsum(highs)],
            "ci_method": "SIMULTANEOUS_STRATUM_HOEFFDING_UNION_BOUND_ALPHA_0.05",
            "design": DESIGN, "warnings": warnings,
            "scientific_validation": "COMPUTED_UNVALIDATED", "ground_truth": False}


def assess_labels(samples, labels, *, expected_aoi_sha256, expected_strata_area_km2):
    """Join an immutable pilot to independently supplied, dated adjudications.

    Required declarations are auditable, not proof of actual source independence.
    Ice/vegetation/uncertain responses must be adjudicated, never forced to dry.
    """
    pending = {"status": "AWAITING_INDEPENDENT_LABELS", "area_km2": None,
               "variance_km4": None, "ci95_km2": None, "ground_truth": False}
    if not samples or len(samples) != len(labels):
        return pending
    expected_strata = {}
    for name, area in expected_strata_area_km2.items():
        if isinstance(area, bool) or not isinstance(area, Real) or not isfinite(area) or area < 0:
            return pending
        if area > 0:
            expected_strata[name] = area
    by_id = {row.get("sample_id"): row for row in labels}
    if len(by_id) != len(labels) or set(by_id) != {row.get("sample_id") for row in samples}:
        return pending
    strata, matrix = {}, [[0., 0.] for _ in range(3)]
    identities = {(row.get("job_id"), row.get("month")) for row in samples}
    if len(identities) != 1:
        return pending
    seen = set()
    for sample in samples:
        identity = sample.get("sample_id")
        if identity in seen:
            return pending
        seen.add(identity)
        if sample.get("aoi_sha256") != expected_aoi_sha256 or sample.get("design") != DESIGN:
            return pending
        label = by_id[identity]
        try:
            reference_date = date.fromisoformat(label.get("reference_date", ""))
        except (TypeError, ValueError):
            return pending
        if (reference_date.strftime("%Y-%m") != sample["month"]
                or label.get("reference_label") not in ("WATER", "DRY")
                or label.get("confidence") != "HIGH"
                or label.get("interpretation_method") != "INDEPENDENT_BLIND_INTERPRETATION"
                or any(not isinstance(label.get(key), str) or not label[key].strip()
                       for key in ("source_id", "reviewer"))):
            return pending
        name = sample.get("stratum")
        if name not in ("UNKNOWN", "WATER_EDGE", "WATER_INTERIOR", "DRY_EDGE", "DRY_INTERIOR"):
            return pending
        area, n = sample.get("stratum_area_km2"), sample.get("stratum_n")
        if (type(n) is not int or n < 2 or isinstance(area, bool)
                or not isinstance(area, Real) or not isfinite(area) or area <= 0):
            return pending
        item = strata.setdefault(name, {"area_km2": area, "n": n, "labels": []})
        if item["area_km2"] != area or item["n"] != n:
            return pending
        binary = int(label["reference_label"] == "WATER")
        item["labels"].append(binary)
        mapped = 0 if name == "UNKNOWN" else (2 if name.startswith("WATER") else 1)
        matrix[mapped][binary] += area / n
    if (set(strata) != set(expected_strata)
            or any(item["area_km2"] != expected_strata[name] for name, item in strata.items())
            or any(len(item["labels"]) != item["n"] for item in strata.values())):
        return pending
    result = estimate_area(strata, design=DESIGN, aoi_sha256=expected_aoi_sha256,
                           expected_aoi_sha256=expected_aoi_sha256)
    result["weighted_matrix_km2"] = matrix
    result["matrix_axes"] = {"rows": ["mapped_unknown", "mapped_dry", "mapped_water"],
                             "columns": ["reference_dry", "reference_water"]}
    return result
