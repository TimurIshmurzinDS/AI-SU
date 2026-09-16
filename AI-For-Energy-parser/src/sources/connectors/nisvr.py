"""Conservative normalization for public NISVR object exports.

No undocumented API URL is assumed. Raw XLSX/JSON acquisition must pass
through IngestionService before these rows are normalized into Bronze.
"""

from __future__ import annotations

import re
from typing import Any


OBJECT_TYPES = {
    "водохранилище": "reservoir",
    "река": "river",
    "большая река": "river",
    "озеро": "lake",
    "гидропост": "hydrological_station",
    "дамба": "dam",
    "плотина": "dam",
    "гидроузел": "hydraulic_structure",
    "канал": "canal",
}

FIELD_ALIASES = {
    "external_object_id": ("id", "object_id", "external_object_id", "код", "ид"),
    "name_ru": ("название", "наименование", "name", "name_ru"),
    "name_kk": ("name_kk", "атауы"),
    "name_en": ("name_en",),
    "object_type": ("тип", "тип объекта", "вид объекта", "object_type"),
    "longitude": ("долгота", "longitude", "lon"),
    "latitude": ("широта", "latitude", "lat"),
    "region": ("область", "регион", "region"),
    "district": ("район", "district"),
    "basin": ("бассейн", "basin"),
    "waterbody_name": ("водный объект", "waterbody_name"),
    "status": ("статус", "status"),
}


def parse_coordinate(value: Any, *, axis: str) -> float | None:
    if value is None or str(value).strip() in {"", "—", "-"}:
        return None
    text = str(value).strip().replace(",", ".")
    direct = re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text)
    if direct:
        coordinate = float(text)
    else:
        match = re.fullmatch(
            r"\s*(\d{1,3})\s*°\s*(\d{1,2})\s*['′]\s*"
            r"(\d{1,2}(?:\.\d+)?)\s*[\"″]?\s*([NSEWСЮВЗ])?\s*",
            text, flags=re.I,
        )
        if not match:
            return None
        degrees, minutes, seconds = map(float, match.groups()[:3])
        if minutes >= 60 or seconds >= 60:
            return None
        coordinate = degrees + minutes / 60 + seconds / 3600
        if (match.group(4) or "").upper() in {"S", "W", "Ю", "З"}:
            coordinate *= -1
    limit = 90 if axis == "latitude" else 180 if axis == "longitude" else None
    if limit is None:
        raise ValueError(f"Unknown axis: {axis}")
    return coordinate if -limit <= coordinate <= limit else None


def normalize_nisvr_row(row: dict[str, Any], *, asset_id: str, row_number: int) -> dict:
    keys = {str(key).casefold().strip(): value for key, value in row.items()}
    normalized: dict[str, Any] = {
        "source_name": "NISVR", "source_asset_id": asset_id,
        "source_locator": {"row": row_number},
    }
    for target, aliases in FIELD_ALIASES.items():
        value = next((keys[name] for name in aliases if name in keys), None)
        if value is None or str(value).strip() in {"", "—", "-"}:
            continue
        normalized[target] = str(value).strip()
    for axis in ("latitude", "longitude"):
        if axis in normalized:
            parsed = parse_coordinate(normalized[axis], axis=axis)
            if parsed is None:
                normalized.setdefault("warnings", []).append(f"INVALID_{axis.upper()}")
                del normalized[axis]
            else:
                normalized[axis] = parsed
    if "object_type" in normalized:
        mapped = OBJECT_TYPES.get(normalized["object_type"].casefold())
        if mapped:
            normalized["canonical_type_candidate"] = mapped
    if "latitude" in normalized and "longitude" in normalized:
        normalized["geometry_type"] = "Point"
        normalized["coordinate_crs"] = "EPSG:4326"
    return normalized
