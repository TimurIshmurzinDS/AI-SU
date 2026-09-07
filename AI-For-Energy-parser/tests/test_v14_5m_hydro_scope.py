from src.scope.hydro_scope import (
    is_target_hydropower_row,
)


def row(
    *,
    region,
    type_="hydropower",
    country="Kazakhstan",
    river="Ili River",
    plant="Test HPP",
    city="Test City",
):
    return {
        "Country/area": country,
        "Type": type_,
        "Subnational unit (state, province)": region,
        "River / Watercourse (hydropower only)": river,
        "Plant / Project name": plant,
        "City": city,
    }


def test_only_hydropower():
    assert not is_target_hydropower_row(
        row(region="Almaty Region", type_="oil/gas")
    )


def test_only_kazakhstan():
    assert not is_target_hydropower_row(
        row(region="Almaty Region", country="Kyrgyzstan")
    )


def test_almaty_is_in_scope():
    assert is_target_hydropower_row(
        row(region="Almaty Region")
    )


def test_jetisu_is_in_scope():
    assert is_target_hydropower_row(
        row(region="Jetisu Region")
    )


def test_outside_region_is_rejected():
    assert not is_target_hydropower_row(
        row(region="East Kazakhstan Region")
    )


def test_jambyl_is_not_wholesale():
    assert not is_target_hydropower_row(
        row(region="Jambyl Region", river="Talas River"),
        config={
            "jambyl_allowed_rivers": [],
            "jambyl_allowed_facilities": [],
            "jambyl_allowed_settlements": [],
        },
    )


def test_jambyl_requires_explicit_source_match():
    assert is_target_hydropower_row(
        row(region="Jambyl Region", river="Talas River"),
        config={
            "jambyl_allowed_rivers": ["talas river"],
            "jambyl_allowed_facilities": [],
            "jambyl_allowed_settlements": [],
        },
    )
