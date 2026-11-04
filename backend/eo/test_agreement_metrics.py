"""Hand-derived cases catch swapped axes and unknown-as-dry mistakes."""
import pytest

from backend.eo.agreement_metrics import agreement_metrics


def test_asymmetric_matrix_preserves_water_omissions_and_unknowns():
    result = agreement_metrics([[10, 2, 3], [4, 60, 20], [1, 5, 35]])
    assert [result[k] for k in ("tp", "fp", "fn", "tn")] == [35, 5, 20, 60]
    assert result["precision"] == pytest.approx(.875)
    assert result["recall"] == pytest.approx(35 / 55)
    assert result["f1"] == pytest.approx(70 / 95)
    assert result["iou"] == pytest.approx(35 / 60)
    assert result["water_area_bias"] == -15
    assert result["joint_valid_area"] == 120
    assert result["total_area"] == 140
    assert result["joint_valid_fraction"] == pytest.approx(120 / 140)
    assert result["unknown_union_area"] == 20
    assert result["ground_truth"] is False


@pytest.mark.parametrize("matrix", [
    [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
    [[4, 3, 2], [1, 0, 0], [5, 0, 0]],
    [[0, 0, 0], [0, 20, 0], [0, 0, 0]],
])
def test_no_water_does_not_mean_perfect_water_accuracy(matrix):
    result = agreement_metrics(matrix)
    for key in ("precision", "recall", "f1", "iou"):
        assert result[key] is None


@pytest.mark.parametrize("matrix", [
    [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
    [[4, 3, 2], [1, 0, 0], [5, 0, 0]],
])
def test_no_joint_valid_area_cannot_publish_zero_water_bias_or_zero_water_estimates(matrix):
    result = agreement_metrics(matrix)
    assert result["joint_valid_area"] == 0
    for key in ("water_area_bias", "evaluated_water_area_joint_valid", "reference_water_area_joint_valid"):
        assert result[key] is None


def test_real_joint_valid_dry_observations_keep_zero_instead_of_missing():
    result = agreement_metrics([[0, 0, 0], [0, 20, 0], [0, 0, 0]])
    assert result["joint_valid_area"] == 20
    for key in ("water_area_bias", "evaluated_water_area_joint_valid", "reference_water_area_joint_valid"):
        assert result[key] == 0


@pytest.mark.parametrize("value", [-1, True, float("nan"), float("inf"), "2", None])
def test_invalid_area_rejected(value):
    with pytest.raises(ValueError):
        agreement_metrics([[value, 0, 0], [0, 1, 0], [0, 0, 1]])


@pytest.mark.parametrize("matrix", [[], [[0] * 3] * 2, [[0] * 4] * 3, None, [0, 0, 0]])
def test_invalid_matrix_shape_rejected(matrix):
    with pytest.raises(ValueError):
        agreement_metrics(matrix)


def test_overflowed_total_rejected():
    with pytest.raises(ValueError):
        agreement_metrics([[1e308] * 3 for _ in range(3)])
