from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CanonicalParameter:
    domain: str
    parameter: str
    unit: str | None


CANONICAL_PARAMETERS = {
    ("hydrology", "critical_level"):
        CanonicalParameter("hydrology", "critical_level", "cm"),
    ("hydrology", "water_level"):
        CanonicalParameter("hydrology", "water_level", "cm"),
    ("hydrology", "water_level_change"):
        CanonicalParameter("hydrology", "water_level_change", "cm"),
    ("hydrology", "discharge"):
        CanonicalParameter("hydrology", "discharge", "m3/s"),
    ("hydrology", "water_state"):
        CanonicalParameter("hydrology", "water_state", None),

    ("reservoir", "normal_level"):
        CanonicalParameter("reservoir", "normal_level", "m"),
    ("reservoir", "normal_volume"):
        CanonicalParameter("reservoir", "normal_volume", "million_m3"),
    ("reservoir", "actual_level"):
        CanonicalParameter("reservoir", "actual_level", "m"),
    ("reservoir", "actual_volume"):
        CanonicalParameter("reservoir", "actual_volume", "million_m3"),
    ("reservoir", "inflow"):
        CanonicalParameter("reservoir", "inflow", "m3/s"),
    ("reservoir", "release"):
        CanonicalParameter("reservoir", "release", "m3/s"),

    ("energy", "capacity"):
        CanonicalParameter("energy", "installed_capacity", "MW"),

    **{
        ("water_quality", parameter):
            CanonicalParameter("water_quality", parameter, unit)
        for parameter, unit in {
            "water_quality_class": None,
            "magnesium": "mg/dm3",
            "chemical_oxygen_demand": "mg/dm3",
            "sulphates": "mg/dm3",
            "total_phosphorus": "mg/dm3",
            "biochemical_oxygen_demand_5d": "mg/dm3",
            "suspended_solids": "mg/dm3",
            "ammonium": "mg/dm3",
            "total_iron": "mg/dm3",
            "total_dissolved_solids": "mg/dm3",
            "mineralization": "mg/dm3",
            "copper": "mg/dm3",
            "dissolved_copper": "mg/dm3",
            "zinc": "mg/dm3",
            "nitrite": "mg/dm3",
            "petroleum_products": "mg/dm3",
            "lead": "mg/dm3",
            "sum_ions": "mg/dm3",
        }.items()
    },
}

DEFAULT_ENTITY_TYPES = {
    "hydrology": "hydrological_station",
    "reservoir": "reservoir",
    "energy": "energy_asset",
}
