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
}

DEFAULT_ENTITY_TYPES = {
    "hydrology": "hydrological_station",
    "reservoir": "reservoir",
    "energy": "energy_asset",
}
