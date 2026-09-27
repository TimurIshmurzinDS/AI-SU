from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NumericRule:
    parameter: str
    expected_units: tuple[str, ...]
    minimum: float | None = None
    maximum: float | None = None
    negative_is_error: bool = False


UNIT_ALIASES = {
    "cm": "cm",
    "см": "cm",
    "centimeter": "cm",
    "centimeters": "cm",

    "m": "m",
    "м": "m",
    "meter": "m",
    "meters": "m",

    "m3/s": "m3/s",
    "m³/s": "m3/s",
    "m3/sec": "m3/s",
    "m³/сек": "m3/s",
    "м3/с": "m3/s",
    "м³/с": "m3/s",
    "м3/сек": "m3/s",
    "м³/сек": "m3/s",

    "million_m3": "million_m3",
    "million m3": "million_m3",
    "mln_m3": "million_m3",
    "млн м3": "million_m3",
    "млн. м3": "million_m3",
    "млн м³": "million_m3",
    "млн. м³": "million_m3",

    "mw": "MW",
    "мвт": "MW",
    "MW": "MW",

    "%": "%",
    "percent": "%",
    "mg/dm3": "mg/dm3",
    "mg/dm³": "mg/dm3",
    "РјРі/РґРј3": "mg/dm3",
}


NUMERIC_RULES: dict[str, NumericRule] = {
    "critical_level":
    NumericRule(
        parameter="critical_level",
        expected_units=("cm",),
        minimum=-1000,
        maximum=20000,
    ),

    "water_level":
    NumericRule(
        parameter="water_level",
        expected_units=("cm",),
        minimum=-1000,
        maximum=20000,
    ),

    "water_level_change":
    NumericRule(
        parameter="water_level_change",
        expected_units=("cm",),
        minimum=-5000,
        maximum=5000,
    ),

    "discharge":
    NumericRule(
        parameter="discharge",
        expected_units=("m3/s",),
        minimum=0,
        maximum=200000,
        negative_is_error=True,
    ),

    "normal_level":
    NumericRule(
        parameter="normal_level",
        expected_units=("m",),
        minimum=-500,
        maximum=10000,
    ),

    "actual_level":
    NumericRule(
        parameter="actual_level",
        expected_units=("m",),
        minimum=-500,
        maximum=10000,
    ),

    "normal_volume":
    NumericRule(
        parameter="normal_volume",
        expected_units=("million_m3",),
        minimum=0,
        maximum=1000000,
        negative_is_error=True,
    ),

    "actual_volume":
    NumericRule(
        parameter="actual_volume",
        expected_units=("million_m3",),
        minimum=0,
        maximum=1000000,
        negative_is_error=True,
    ),

    "inflow":
    NumericRule(
        parameter="inflow",
        expected_units=("m3/s",),
        minimum=0,
        maximum=200000,
        negative_is_error=True,
    ),

    "release":
    NumericRule(
        parameter="release",
        expected_units=("m3/s",),
        minimum=0,
        maximum=200000,
        negative_is_error=True,
    ),

    "capacity":
    NumericRule(
        parameter="capacity",
        expected_units=("MW",),
        minimum=0,
        maximum=100000,
        negative_is_error=True,
    ),
}

for _water_quality_parameter in (
    "magnesium", "chemical_oxygen_demand", "sulphates",
    "total_phosphorus", "biochemical_oxygen_demand_5d",
    "suspended_solids", "ammonium", "total_iron",
    "total_dissolved_solids", "mineralization", "copper",
    "dissolved_copper", "zinc", "nitrite", "petroleum_products",
    "lead", "sum_ions",
):
    NUMERIC_RULES[_water_quality_parameter] = NumericRule(
        parameter=_water_quality_parameter,
        expected_units=("mg/dm3",),
        minimum=0,
        maximum=1_000_000,
        negative_is_error=True,
    )

NUMERIC_RULES["water_quality_class"] = NumericRule(
    parameter="water_quality_class",
    expected_units=(),
    minimum=1,
    maximum=5,
)


BLOCKING_NUMERIC_FLAGS = {
    "CORRUPT_NUMERIC_GLYPH",
    "AMBIGUOUS_NUMERIC_VALUE",
    "NUMERIC_PARSE_UNCERTAIN",
}

ENTITY_REVIEW_FLAGS = {
    "NEEDS_ENTITY_REVIEW",
    "AMBIGUOUS_ENTITY_REPAIR",
}

STALE_ENTITY_FLAGS_AFTER_REPAIR = {
    "CORRUPT_ENTITY_NAME",
    "CORRUPT_ENTITY_GLYPH",
    "CORRUPT_TEXT_ENCODING",
}


def normalize_unit(
    unit: str | None,
) -> str | None:
    if unit is None:
        return None

    text = " ".join(
        str(unit).strip().split()
    )

    if not text:
        return None

    return (
        UNIT_ALIASES.get(
            text,
            UNIT_ALIASES.get(
                text.casefold(),
                text,
            ),
        )
    )


def numeric_value(
    value: Any,
) -> float | None:
    if isinstance(
        value,
        bool,
    ):
        return None

    if isinstance(
        value,
        (int, float),
    ):
        return float(value)

    if isinstance(
        value,
        str,
    ):
        text = (
            value.strip()
            .replace(" ", "")
            .replace(",", ".")
        )

        try:
            return float(text)
        except ValueError:
            return None

    return None
