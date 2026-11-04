"""Catch unweighted estimates, incomplete labels and changed sampling design."""
import pytest
from shapely.geometry import Point, box
from shapely.ops import unary_union

from backend.eo.accuracy_sampling import build_strata, sample_strata, estimate_area, assess_labels


def test_five_strata_partition_aoi_and_keep_unknown_separate():
    aoi = box(0, 0, 1000, 1000)
    water, dry = box(0, 0, 400, 1000), box(400, 0, 900, 1000)
    strata = build_strata(aoi, water, dry)
    assert set(strata) == {"UNKNOWN", "WATER_EDGE", "WATER_INTERIOR", "DRY_EDGE", "DRY_INTERIOR"}
    assert strata["UNKNOWN"].area == pytest.approx(100000)
    assert sum(g.area for g in strata.values()) == pytest.approx(1000000)
    assert unary_union(list(strata.values())).symmetric_difference(aoi).area < 1e-6
    for a, left in strata.items():
        for b, right in strata.items():
            if a != b:
                assert left.intersection(right).area < 1e-6
    # AOI boundary is also a classified water boundary.
    assert strata["WATER_EDGE"].contains(Point(10, 500))
    assert strata["WATER_INTERIOR"].contains(Point(200, 500))


def test_overlapping_or_out_of_aoi_classes_fail_closed():
    with pytest.raises(ValueError):
        build_strata(box(0, 0, 10, 10), box(0, 0, 8, 10), box(5, 0, 10, 10))
    with pytest.raises(ValueError):
        build_strata(box(0, 0, 10, 10), box(-2, 0, 5, 10), box(5, 0, 10, 10))


def test_no_water_or_no_observations_still_partition_aoi():
    from shapely.geometry import GeometryCollection
    empty = GeometryCollection()
    aoi = box(0, 0, 100, 100)
    dry = build_strata(aoi, empty, aoi)
    assert dry["DRY_INTERIOR"].area == 10000
    assert dry["WATER_EDGE"].area == 0
    unknown = build_strata(aoi, empty, empty)
    assert unknown["UNKNOWN"].area == 10000


def test_samples_reproducible_inside_correct_strata_with_blank_labels():
    strata = build_strata(box(0, 0, 1000, 1000), box(0, 0, 400, 1000), box(400, 0, 900, 1000))
    first = sample_strata(strata, job_id="test", month="2024-05", aoi_sha256="a" * 64)
    assert first == sample_strata(strata, job_id="test", month="2024-05", aoi_sha256="a" * 64)
    assert len(first) == 150
    assert sum(row["stratum"] == "UNKNOWN" for row in first) == 30
    for row in first:
        assert strata[row["stratum"]].contains(Point(row["x"], row["y"]))
        assert row["reference_label"] is None
        assert row["source_id"] is None


def test_point_ids_do_not_encode_enumerable_stratum_names():
    import hashlib
    strata = build_strata(box(0, 0, 1000, 1000), box(0, 0, 400, 1000), box(400, 0, 900, 1000))
    rows = sample_strata(strata, job_id="test", month="2024-05", aoi_sha256="a" * 64)
    leaked_ids = {hashlib.sha256(f"test|2024-05|{name}|accuracy-pilot-20261023-v1|{i}".encode()).hexdigest()[:24]
                  for name in strata for i in range(30)}
    assert not leaked_ids.intersection(row["sample_id"] for row in rows)


def labelled_strata():
    return {"large": {"area_km2": 90, "labels": [1] * 2 + [0] * 8},
            "small": {"area_km2": 10, "labels": [1] * 8 + [0] * 2}}


def test_area_weighted_estimator_is_26_not_50():
    result = estimate_area(labelled_strata(), design="STRATIFIED_IID_WITH_REPLACEMENT",
                           aoi_sha256="a" * 64, expected_aoi_sha256="a" * 64)
    assert result["area_km2"] == pytest.approx(26)
    assert result["variance_km4"] == pytest.approx(145.77777777777777)
    assert result["ci95_km2"][0] <= 26 <= result["ci95_km2"][1]
    assert result["status"] == "PILOT_ESTIMATE_ONLY"


@pytest.mark.parametrize("failure", ["missing", "small", "design", "geometry", "invalid"])
def test_incomplete_or_incompatible_labels_never_create_confidence_interval(failure):
    strata = labelled_strata()
    design = "STRATIFIED_IID_WITH_REPLACEMENT"
    aoi_hash = "a" * 64
    if failure == "missing":
        strata["large"]["labels"][0] = None
    if failure == "small":
        strata["small"]["labels"] = [1]
    if failure == "design":
        design = "HAND_PICKED"
    if failure == "geometry":
        aoi_hash = "b" * 64
    if failure == "invalid":
        strata["small"]["labels"][0] = "ice"
    result = estimate_area(strata, design=design, aoi_sha256=aoi_hash, expected_aoi_sha256="a" * 64)
    assert result["status"] == "AWAITING_INDEPENDENT_LABELS"
    assert result["area_km2"] is None
    assert result["ci95_km2"] is None


def test_unanimous_pilot_labels_do_not_imply_zero_uncertainty():
    result = estimate_area({"dry": {"area_km2": 100, "labels": [0] * 30}},
                           design="STRATIFIED_IID_WITH_REPLACEMENT",
                           aoi_sha256="a" * 64, expected_aoi_sha256="a" * 64)
    assert result["area_km2"] == 0
    assert result["ci95_km2"][1] > 0
    assert result["warnings"]


@pytest.mark.parametrize("area", [-1, float("nan"), float("inf"), True])
def test_invalid_stratum_area_rejected(area):
    with pytest.raises(ValueError):
        estimate_area({"x": {"area_km2": area, "labels": [0, 1]}},
                      design="STRATIFIED_IID_WITH_REPLACEMENT", aoi_sha256="a" * 64,
                      expected_aoi_sha256="a" * 64)


def pilot_labels():
    samples, labels = [], []
    for index in range(4):
        samples.append({"sample_id": str(index), "job_id": "job", "month": "2024-05",
            "aoi_sha256": "a" * 64, "design": "STRATIFIED_IID_WITH_REPLACEMENT",
            "stratum": "WATER_EDGE" if index < 2 else "DRY_INTERIOR",
            "stratum_area_km2": 90 if index < 2 else 10, "stratum_n": 2})
        labels.append({"sample_id": str(index), "reference_label": "WATER" if index % 2 else "DRY",
            "source_id": "dated-independent-image", "reference_date": "2024-05-15",
            "reviewer": "reviewer-A", "confidence": "HIGH",
            "interpretation_method": "INDEPENDENT_BLIND_INTERPRETATION"})
    return samples, labels


def test_label_import_joins_by_id_and_weights_confusion_matrix_by_area():
    samples, labels = pilot_labels()
    result = assess_labels(samples, list(reversed(labels)), expected_aoi_sha256="a" * 64,
                           expected_strata_area_km2={"WATER_EDGE": 90, "DRY_INTERIOR": 10})
    assert result["area_km2"] == 50
    assert result["weighted_matrix_km2"] == [[0, 0], [5, 5], [45, 45]]
    assert result["scientific_validation"] == "COMPUTED_UNVALIDATED"


@pytest.mark.parametrize("bad", ["missing", "date", "source", "method", "duplicate", "unknown", "geometry", "count"])
def test_unadjudicated_or_mismatched_labels_do_not_create_estimate(bad):
    samples, labels = pilot_labels()
    if bad == "missing":
        labels.pop()
    elif bad == "date":
        labels[0]["reference_date"] = "2025-05-15"
    elif bad == "source":
        labels[0]["source_id"] = ""
    elif bad == "method":
        labels[0]["interpretation_method"] = "AUTO_JRC"
    elif bad == "duplicate":
        labels[0]["sample_id"] = "1"
    elif bad == "unknown":
        labels[0]["reference_label"] = "ICE"
    elif bad == "geometry":
        samples[0]["aoi_sha256"] = "b" * 64
    elif bad == "count":
        samples[0]["stratum_n"] = 30
    result = assess_labels(samples, labels, expected_aoi_sha256="a" * 64,
                           expected_strata_area_km2={"WATER_EDGE": 90, "DRY_INTERIOR": 10})
    assert result["status"] == "AWAITING_INDEPENDENT_LABELS"
    assert result["ci95_km2"] is None


def test_omitted_entire_stratum_cannot_be_a_full_aoi_estimate():
    samples, labels = pilot_labels()
    result = assess_labels(samples[:2], labels[:2], expected_aoi_sha256="a" * 64,
                           expected_strata_area_km2={"WATER_EDGE": 90, "DRY_INTERIOR": 10})
    assert result["status"] == "AWAITING_INDEPENDENT_LABELS"
