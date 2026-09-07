from src.web_projection.preflight import NUMERIC_UNITS


def test_numeric_units_are_explicit():
    assert NUMERIC_UNITS == {
        "count",
        "MW",
        "GW",
        "TWh",
        "percent",
    }


def test_dataset_release_date_is_not_numeric_unit():
    assert "month_precision" not in NUMERIC_UNITS
