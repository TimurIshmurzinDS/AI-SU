from __future__ import annotations

import json
import re
from pathlib import Path


TARGET_COUNTRY = "kazakhstan"

REGION_ALIASES = {
    "almaty": "Almaty Region",
    "almaty region": "Almaty Region",
    "almaty oblast": "Almaty Region",
    "алматинская область": "Almaty Region",
    "алматы облысы": "Almaty Region",

    "jetisu": "Jetisu Region",
    "jetisu region": "Jetisu Region",
    "jetisu oblysy": "Jetisu Region",
    "zhetysu": "Jetisu Region",
    "zhetysu region": "Jetisu Region",
    "жетысуская область": "Jetisu Region",
    "жетісу облысы": "Jetisu Region",

    "jambyl": "Jambyl Region",
    "jambyl region": "Jambyl Region",
    "jambyl oblysy": "Jambyl Region",
    "zhambyl": "Jambyl Region",
    "zhambyl region": "Jambyl Region",
    "жамбылская область": "Jambyl Region",
    "жамбыл облысы": "Jambyl Region",
}

TARGET_FULL_REGIONS = {
    "Almaty Region",
    "Jetisu Region",
}

TARGET_PARTIAL_REGION = "Jambyl Region"

JAMBYL_DISTRICT_ALIASES = {
    # Moiynkum / Moyynkum / Moinkum
    "moiynkum district": "Moiynkum District",
    "moyinkum district": "Moiynkum District",
    "moyynkum district": "Moiynkum District",
    "moinkum district": "Moiynkum District",
    "moiynkum": "Moiynkum District",
    "moyinkum": "Moiynkum District",
    "moyynkum": "Moiynkum District",
    "moinkum": "Moiynkum District",
    "мойынкумский район": "Moiynkum District",
    "моиынкумский район": "Moiynkum District",
    "моинкумский район": "Moiynkum District",
    "мойынқұм ауданы": "Moiynkum District",

    # Korday / Kordai
    "korday district": "Korday District",
    "kordai district": "Korday District",
    "korday": "Korday District",
    "kordai": "Korday District",
    "кордайский район": "Korday District",
    "қордай ауданы": "Korday District",

    # Shu / Chu
    "shu district": "Shu District",
    "chu district": "Shu District",
    "shu": "Shu District",
    "chu": "Shu District",
    "шуский район": "Shu District",
    "шу ауданы": "Shu District",
}

TARGET_JAMBYL_DISTRICTS = {
    "Moiynkum District",
    "Korday District",
    "Shu District",
}

HYDRO_ENTITY_TYPES = {
    "country",
    "region",
    "settlement",
    "river",
    "lake",
    "reservoir",
    "hydropower_plant",
    "hydrological_station",
    "organization",
    "observation_summary",
    "parameter",
}


def clean(value) -> str:
    return " ".join(str(value or "").strip().split())


def clean_key(value) -> str:
    text = clean(value).casefold()
    text = re.sub(r"[,_;:/()]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_region(value: str | None) -> str | None:
    text = clean(value)
    if not text:
        return None
    return REGION_ALIASES.get(text.casefold(), text)


def normalize_jambyl_district(value: str | None) -> str | None:
    key = clean_key(value)
    if not key:
        return None

    if key in JAMBYL_DISTRICT_ALIASES:
        return JAMBYL_DISTRICT_ALIASES[key]

    # Source cells sometimes contain a longer descriptor.
    for alias, canonical in sorted(
        JAMBYL_DISTRICT_ALIASES.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        if alias in key:
            return canonical

    return None


def load_scope_config(
    path: str | Path = "config/hydro_scope.json",
) -> dict:
    path = Path(path)

    if not path.exists():
        return {
            "jambyl_allowed_districts": sorted(
                TARGET_JAMBYL_DISTRICTS
            ),
            "jambyl_allowed_rivers": [],
            "jambyl_allowed_facilities": [],
            "jambyl_allowed_settlements": [],
        }

    payload = json.loads(
        path.read_text(encoding="utf-8")
    )

    return {
        "jambyl_allowed_districts": [
            clean(x)
            for x in payload.get(
                "jambyl_allowed_districts",
                sorted(TARGET_JAMBYL_DISTRICTS),
            )
            if clean(x)
        ],
        "jambyl_allowed_rivers": [
            clean_key(x)
            for x in payload.get(
                "jambyl_allowed_rivers",
                [],
            )
            if clean(x)
        ],
        "jambyl_allowed_facilities": [
            clean_key(x)
            for x in payload.get(
                "jambyl_allowed_facilities",
                [],
            )
            if clean(x)
        ],
        "jambyl_allowed_settlements": [
            clean_key(x)
            for x in payload.get(
                "jambyl_allowed_settlements",
                [],
            )
            if clean(x)
        ],
    }


def row_jambyl_district(row: dict) -> str | None:
    # GEM uses both of these location levels depending on the source row.
    for field in (
        "Major area (prefecture, district)",
        "Local area (taluk, county)",
        "City",
    ):
        district = normalize_jambyl_district(
            row.get(field)
        )
        if district:
            return district
    return None


def jambyl_row_allowed(
    row: dict,
    *,
    config: dict | None = None,
) -> bool:
    config = config or load_scope_config()

    district = row_jambyl_district(row)

    allowed_districts = set(
        config.get(
            "jambyl_allowed_districts",
            TARGET_JAMBYL_DISTRICTS,
        )
    )

    if district and district in allowed_districts:
        return True

    # Explicit source-backed overrides remain possible for a river/HPP/settlement
    # when district fields are absent in a particular source.
    river = clean_key(
        row.get(
            "River / Watercourse (hydropower only)"
        )
    )
    plant = clean_key(
        row.get("Plant / Project name")
    )
    city = clean_key(
        row.get("City")
    )

    return bool(
        (
            river
            and river
            in set(
                config.get(
                    "jambyl_allowed_rivers",
                    [],
                )
            )
        )
        or (
            plant
            and plant
            in set(
                config.get(
                    "jambyl_allowed_facilities",
                    [],
                )
            )
        )
        or (
            city
            and city
            in set(
                config.get(
                    "jambyl_allowed_settlements",
                    [],
                )
            )
        )
    )


def is_target_hydropower_row(
    row: dict,
    *,
    config: dict | None = None,
) -> bool:
    if clean(
        row.get("Country/area")
    ).casefold() != TARGET_COUNTRY:
        return False

    if clean(
        row.get("Type")
    ).casefold() != "hydropower":
        return False

    region = normalize_region(
        row.get(
            "Subnational unit (state, province)"
        )
    )

    if region in TARGET_FULL_REGIONS:
        return True

    if region == TARGET_PARTIAL_REGION:
        return jambyl_row_allowed(
            row,
            config=config,
        )

    return False


def entity_region_name(entity) -> str | None:
    metadata = (
        getattr(entity, "metadata", {})
        or {}
    )

    for value in (
        metadata.get("subnational_unit_source"),
        metadata.get("region"),
        getattr(entity, "region", None),
    ):
        normalized = normalize_region(value)
        if normalized:
            return normalized

    return None


def entity_jambyl_district(entity) -> str | None:
    metadata = (
        getattr(entity, "metadata", {})
        or {}
    )

    for value in (
        metadata.get("major_area"),
        metadata.get("local_area"),
        metadata.get("city"),
        metadata.get("district"),
    ):
        district = normalize_jambyl_district(value)
        if district:
            return district

    return None


def is_target_region_name(
    value: str | None,
) -> bool:
    normalized = normalize_region(value)
    return normalized in (
        TARGET_FULL_REGIONS
        | {TARGET_PARTIAL_REGION}
    )


def entity_is_in_geographic_scope(
    entity,
    *,
    related_region_names: set[str] | None = None,
) -> bool:
    regions = {
        normalize_region(x)
        for x in (
            related_region_names
            or set()
        )
        if normalize_region(x)
    }

    direct = entity_region_name(entity)
    if direct:
        regions.add(direct)

    if regions & TARGET_FULL_REGIONS:
        return True

    if TARGET_PARTIAL_REGION in regions:
        return (
            entity_jambyl_district(entity)
            in TARGET_JAMBYL_DISTRICTS
        )

    return False
