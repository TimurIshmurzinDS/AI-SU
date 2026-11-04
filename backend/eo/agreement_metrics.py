"""Area-based product agreement, not independent scientific accuracy.

Rows are the evaluated product, columns the comparison product. Classes:
0 unknown, 1 dry, 2 water. Area units are inherited unchanged from the input.
"""
from math import fsum, isfinite
from numbers import Real


def agreement_metrics(matrix: list[list[float]]) -> dict:
    if not isinstance(matrix, (list, tuple)) or len(matrix) != 3:
        raise ValueError("Expected a 3x3 area matrix")
    values = []
    for row in matrix:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError("Expected a 3x3 area matrix")
        for value in row:
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError("Areas must be finite non-negative numbers")
            try:
                valid = isfinite(value) and value >= 0
            except OverflowError:
                valid = False
            if not valid:
                raise ValueError("Areas must be finite non-negative numbers")
            values.append(float(value))
    try:
        total = fsum(values)
    except OverflowError as exc:
        raise ValueError("Area total overflow") from exc
    tp, fp, fn, tn = values[8], values[7], values[5], values[4]
    common = fsum((tp, fp, fn, tn))

    def ratio(numerator, denominator):
        return numerator / denominator if denominator else None

    # Scale F1 before doubling to avoid overflow with otherwise valid large areas.
    water_union = fsum((tp, fp, fn))
    f1 = ratio(tp, tp + (fp / 2 + fn / 2))
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
        "f1": f1, "iou": ratio(tp, water_union),
        # With no comparable spatial support, zero is not an observed estimate.
        # Raw matrix cells and joint_valid_area remain zero for auditability.
        "water_area_bias": fp - fn if common > 0 else None,
        "evaluated_water_area_joint_valid": tp + fp if common > 0 else None,
        "reference_water_area_joint_valid": tp + fn if common > 0 else None,
        "joint_valid_area": common, "total_area": total,
        "joint_valid_fraction": ratio(common, total),
        "unknown_union_area": total - common,
        "evaluated_unknown_area": fsum(values[:3]),
        "reference_unknown_area": fsum(values[::3]),
        "agreement_fraction": ratio(tp + tn, common),
        "ground_truth": False,
    }
