from __future__ import annotations

import calendar
import hashlib
import json
import math
import re
import shutil
import tempfile
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.canonical.entity_registry import EntityRegistry
from src.canonical.models import CanonicalEntity, EntitySourceRef
from src.canonical.relations import CanonicalAssertion, CanonicalRelation
from src.canonical.normalization import normalized_entity_name
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.ids import alias_id, parameter_id, source_id
from src.dwh.loader import DWHLoader
from src.ingestion.checksum import calculate_sha256
from src.ingestion.service import IngestionService
from src.storage.catalog import AssetCatalog
from src.semantics.ids import assertion_id, relation_id
from src.canonical.reviewed_equivalence import (
    HYDROPOST_WATER_OBJECT_CANONICAL_IDS,
)
from src.semantics.store import SemanticStore


SOURCE_NAME = "hydroposts-ibb"
SOURCE_TYPE = "curated_hydropost_registry"
ENTITY_NAMESPACE = uuid.UUID("21029724-d67f-47c8-b304-68bb0be9e2cb")
FACT_NAMESPACE = uuid.UUID("d5609900-71cf-4a8c-a39b-d951855a68f5")


def _water_name_key(value: Any) -> str:
    """Comparable key for an explicitly named station water object."""
    text = normalized_entity_name(str(value or ""))
    text = re.sub(
        r"^(?:р(?:ека)?|оз(?:еро)?|вдхр|водохранилище)\.?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\s+(?:river|lake|reservoir|река|озеро|водохранилище)$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"[^0-9a-zа-яәғқңөұүһі]+", "", text.casefold())
    # Documented spelling variants in HydroPosts_IBB versus the curated
    # hydrography sources.  These are aliases, not fuzzy proximity matches.
    return {
        "иле": "или",
        "іле": "или",
        "капчагайское": "капшагайское",
    }.get(text, text)


def _water_entity_type(name: str, station_kind: str | None) -> str:
    key = str(name or "").strip().casefold()
    if key.startswith(("оз.", "оз ", "озеро")):
        return "lake"
    if key.startswith(("вдхр", "водохранилище")) or "водохранилищ" in key:
        return "reservoir"
    # The master and river-detail sheets explicitly identify the remaining
    # values as watercourses.  No coordinate-only inference is used.
    return "river"

EXPECTED_FILES = {
    "stations": "Список гидрологических постов.xlsx",
    "coordinates": "Координаты постов.xlsx",
    "river_details": "Список постов на реках и каналах_ИББ.xlsx",
    "lake_details": "Список постов на озерах и водохранилищах_ИББ.xlsx",
    "discharge": "Consumption_IBB_Combined.xlsx",
    "level": "Level_IBB_Combined.xlsx",
}

SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS dim_hydrological_station (
    station_entity_id TEXT PRIMARY KEY
        REFERENCES dim_entity(entity_id)
        ON DELETE CASCADE,
    post_code BIGINT NOT NULL UNIQUE,
    basin TEXT,
    water_object_name TEXT,
    water_object_code BIGINT,
    station_name TEXT,
    station_kind TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    coordinate_crs TEXT,
    coordinate_source TEXT,
    distance_from_mouth_km DOUBLE PRECISION,
    catchment_area_km2 DOUBLE PRECISION,
    water_surface_area_km2 DOUBLE PRECISION,
    zero_mark_m DOUBLE PRECISION,
    height_system TEXT,
    opened_on DATE,
    closed_on DATE,
    changed_on DATE,
    station_status TEXT,
    affiliation TEXT,
    source_name TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_hydrological_station_coords
    ON dim_hydrological_station(latitude, longitude)
    WHERE latitude IS NOT NULL AND longitude IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_hydrological_station_water_object
    ON dim_hydrological_station(water_object_name, water_object_code);

CREATE OR REPLACE VIEW vw_hydrological_station_map AS
SELECT
    s.station_entity_id,
    e.canonical_name AS station_name,
    s.post_code,
    s.basin,
    s.water_object_name,
    s.water_object_code,
    s.station_kind,
    s.latitude,
    s.longitude,
    s.coordinate_crs,
    s.coordinate_source,
    s.distance_from_mouth_km,
    s.catchment_area_km2,
    s.water_surface_area_km2,
    s.zero_mark_m,
    s.height_system,
    s.opened_on,
    s.closed_on,
    s.changed_on,
    s.station_status,
    s.affiliation,
    s.source_name,
    s.metadata
FROM dim_hydrological_station s
JOIN dim_entity e ON e.entity_id = s.station_entity_id
WHERE s.latitude IS NOT NULL
  AND s.longitude IS NOT NULL;

CREATE OR REPLACE VIEW vw_hydropost_observations AS
SELECT
    s.post_code,
    e.canonical_name AS station_name,
    s.water_object_name,
    COALESCE(NULLIF(s.metadata->>'scope', ''), s.basin) AS basin,
    s.latitude,
    s.longitude,
    p.parameter_name,
    f.observation_date,
    f.value_numeric,
    f.value_text,
    f.unit,
    f.domain,
    f.canonical_metadata,
    s.station_entity_id AS entity_id,
    s.basin AS basin_code
FROM fact_observation f
JOIN dim_entity e ON e.entity_id = f.entity_id
JOIN dim_hydrological_station s ON s.station_entity_id = f.entity_id
JOIN dim_parameter p ON p.parameter_id = f.parameter_id
WHERE f.domain = 'hydrology'
  AND f.observation_date >= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER - 2, 1, 1)
  AND f.observation_date <= make_date(EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER, 12, 31);
"""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _split_river_station_descriptor(value: Any) -> tuple[str | None, str | None]:
    """Split an explicit water-object / station registry label."""
    text_value = str(value or "").strip()
    parts = re.split(r"\s+[\-\u2013\u2014]\s+", text_value, maxsplit=1)
    if len(parts) != 2:
        return None, None
    water_object = re.sub(
        r"^(?:\u0440\.?|\u0440\u0435\u043a\u0430|\u043e\u0437\.?|\u043e\u0437\u0435\u0440\u043e|\u0432\u0434\u0445\u0440\.?|\u0432\u043e\u0434\u043e\u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0435)\s*",
        "",
        parts[0],
        flags=re.I,
    ).strip()
    station = parts[1].strip()
    return (water_object or None), (station or None)


def _clean(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _text(value: Any) -> str | None:
    value = _clean(value)
    if value is None:
        return None
    return str(value).strip() or None


def _int(value: Any) -> int | None:
    value = _clean(value)
    if value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    value = _clean(value)
    if value is None:
        return None
    try:
        result = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None




def _coordinate(value: Any) -> float | None:
    value = _clean(value)
    if value is None:
        return None

    if isinstance(value, (int, float)):
        return _float(value)

    text = str(value).strip().replace(",", ".")

    # Three rows in the curated coordinate workbook use DD.MM SS notation,
    # e.g. ``48.10 02`` = 48°10'02". Preserve those real source
    # coordinates instead of dropping them as malformed decimals.
    match = re.fullmatch(r"(\d{2,3})\.(\d{2})\s+(\d{2})", text)
    if match:
        degrees = int(match.group(1))
        minutes = int(match.group(2))
        seconds = int(match.group(3))
        if minutes < 60 and seconds < 60:
            return degrees + minutes / 60.0 + seconds / 3600.0

    return _float(text)

def _date(value: Any) -> date | None:
    value = _clean(value)
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        # Excel serial date. 1899-12-30 is the convention used by pandas/openpyxl.
        try:
            return (pd.Timestamp("1899-12-30") + pd.to_timedelta(float(value), unit="D")).date()
        except Exception:
            return None
    parsed = pd.to_datetime(str(value), errors="coerce", dayfirst=True)
    if pd.isna(parsed):
        return None
    return parsed.date()


def _month(value: Any) -> tuple[date, date, date] | None:
    text = _text(value)
    if not text:
        return None
    try:
        first = datetime.strptime(text[:7], "%Y-%m").date().replace(day=1)
    except ValueError:
        parsed = pd.to_datetime(text, errors="coerce")
        if pd.isna(parsed):
            return None
        first = parsed.date().replace(day=1)
    last = date(first.year, first.month, calendar.monthrange(first.year, first.month)[1])
    return first, last, last


def _stable_entity_id(post_code: int) -> str:
    return "ent_" + uuid.uuid5(ENTITY_NAMESPACE, f"hydrological_station|{post_code}").hex


def _stable_fact_id(post_code: int, parameter: str, observation_date: date) -> str:
    raw = f"{SOURCE_NAME}|{post_code}|hydrology|{parameter}|{observation_date.isoformat()}"
    return "cf_" + uuid.uuid5(FACT_NAMESPACE, raw).hex


def _canonical_station_name(water_object: str | None, station_name: str | None, post_code: int) -> str:
    water_object = (water_object or "").strip()
    station_name = (station_name or "").strip()
    if water_object and station_name:
        return f"{water_object} - {station_name}"
    if station_name:
        return station_name
    if water_object:
        return f"{water_object} - пост {post_code}"
    return f"Гидрологический пост {post_code}"


@dataclass
class BundleData:
    root: Path
    files: dict[str, Path]
    stations: dict[int, dict[str, Any]]
    discharge_rows: list[dict[str, Any]]
    level_rows: list[dict[str, Any]]

    def stats(self) -> dict[str, Any]:
        coordinate_count = sum(
            1
            for item in self.stations.values()
            if item.get("latitude") is not None and item.get("longitude") is not None
        )
        return {
            "files": len(self.files),
            "stations": len(self.stations),
            "stations_with_coordinates": coordinate_count,
            "stations_missing_coordinates": len(self.stations) - coordinate_count,
            "discharge_observations": len(self.discharge_rows),
            "level_observations": len(self.level_rows),
            "total_observations": len(self.discharge_rows) + len(self.level_rows),
        }


class HydroPostsIBBBundleReader:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        self._tmp: tempfile.TemporaryDirectory[str] | None = None

    def __enter__(self) -> "HydroPostsIBBBundleReader":
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def _root(self) -> Path:
        if self.path.is_dir():
            return self.path
        if self.path.is_file() and self.path.suffix.lower() == ".zip":
            self._tmp = tempfile.TemporaryDirectory(prefix="hydroposts_ibb_")
            root = Path(self._tmp.name)
            with zipfile.ZipFile(self.path) as archive:
                archive.extractall(root)
            return root
        raise FileNotFoundError(
            f"HydroPosts IBB path must be a ZIP or directory: {self.path}"
        )

    @staticmethod
    def _find(root: Path, filename: str) -> Path:
        matches = [p for p in root.rglob(filename) if p.is_file()]
        if not matches:
            raise FileNotFoundError(f"Required HydroPosts IBB file not found: {filename}")
        return matches[0]

    def read(self) -> BundleData:
        root = self._root()
        files = {key: self._find(root, name) for key, name in EXPECTED_FILES.items()}

        stations: dict[int, dict[str, Any]] = {}

        base = pd.read_excel(files["stations"])
        for row_number, row in enumerate(base.to_dict(orient="records"), start=2):
            code = _int(row.get("Код_поста"))
            if code is None:
                continue
            stations[code] = {
                "post_code": code,
                "basin": _text(row.get("Бассейн")),
                "water_object_name": _text(row.get("Водный_объект")),
                "water_object_code": _int(row.get("Код_водного_объекта")),
                "station_name": _text(row.get("Имя поста")),
                "station_kind": "hydrological_station",
                "source_rows": {"stations": row_number},
                "aliases": [],
            }

        coordinates = pd.read_excel(files["coordinates"])
        for row_number, row in enumerate(coordinates.to_dict(orient="records"), start=2):
            code = _int(row.get("Код_поста"))
            if code is None:
                continue
            item = stations.setdefault(code, {"post_code": code, "source_rows": {}, "aliases": []})
            item["latitude"] = _coordinate(row.get("Ширина"))
            item["longitude"] = _coordinate(row.get("Долгота"))
            item["coordinate_crs"] = "EPSG:4326"
            item["coordinate_source"] = EXPECTED_FILES["coordinates"]
            item.setdefault("source_rows", {})["coordinates"] = row_number

        river_details = pd.read_excel(files["river_details"])
        for row_number, row in enumerate(river_details.to_dict(orient="records"), start=2):
            code = _int(row.get("Код поста"))
            if code is None:
                continue
            item = stations.setdefault(code, {"post_code": code, "source_rows": {}, "aliases": []})
            item["station_kind"] = "river_or_canal"
            item["water_object_code"] = item.get("water_object_code") or _int(row.get("Код водного объекта"))
            item["distance_from_mouth_km"] = _float(row.get("Расстояние от устья, км"))
            item["catchment_area_km2"] = _float(row.get("Площадь водосбора, км²"))
            item["zero_mark_m"] = _float(row.get("Отметка нуля, м"))
            item["height_system"] = _text(row.get("Система высот"))
            item["opened_on"] = _date(row.get("Дата открытия"))
            item["changed_on"] = _date(row.get("Доп. дата (перенос/изменение)"))
            item["station_status"] = _text(row.get("Статус"))
            item["affiliation"] = _text(row.get("Принадлежность"))
            raw_name = _text(row.get("Водный объект"))
            if raw_name:
                item.setdefault("aliases", []).append(raw_name)
                water_object, station = _split_river_station_descriptor(raw_name)
                item["water_object_name"] = item.get("water_object_name") or water_object
                item["station_name"] = item.get("station_name") or station
            item.setdefault("source_rows", {})["river_details"] = row_number

        lake_details = pd.read_excel(files["lake_details"])
        for row_number, row in enumerate(lake_details.to_dict(orient="records"), start=2):
            code = _int(row.get("Код поста"))
            if code is None:
                continue
            item = stations.setdefault(code, {"post_code": code, "source_rows": {}, "aliases": []})
            item["station_kind"] = "lake_or_reservoir"
            item["water_object_code"] = item.get("water_object_code") or _int(row.get("Код водного объекта"))
            item["catchment_area_km2"] = _float(row.get("Площадь водосбора, км²"))
            item["water_surface_area_km2"] = _float(row.get("Площадь зеркала водоема, км²"))
            item["zero_mark_m"] = _float(row.get("Отметка нуля, м"))
            item["height_system"] = _text(row.get("Система высот"))
            item["opened_on"] = _date(row.get("Дата открытия"))
            item["closed_on"] = _date(row.get("Дата закрытия"))
            item["changed_on"] = _date(row.get("Доп. дата (перенос/изменение)"))
            item["station_status"] = _text(row.get("Статус"))
            item["affiliation"] = _text(row.get("Принадлежность поста"))
            raw_name = _text(row.get("Местоположение поста"))
            if raw_name:
                item.setdefault("aliases", []).append(raw_name)
                water_object, station = _split_river_station_descriptor(raw_name)
                item["water_object_name"] = item.get("water_object_name") or water_object
                item["station_name"] = item.get("station_name") or station
            item.setdefault("source_rows", {})["lake_details"] = row_number

        discharge_rows = self._read_observations(
            files["discharge"],
            parameter="discharge",
            value_column="Расход_воды_Значение",
            unit="m3/s",
        )
        level_rows = self._read_observations(
            files["level"],
            parameter="water_level",
            value_column="Уровень_воды_Значение",
            unit="cm",
        )

        return BundleData(
            root=root,
            files=files,
            stations=stations,
            discharge_rows=discharge_rows,
            level_rows=level_rows,
        )

    @staticmethod
    def _read_observations(
        path: Path,
        *,
        parameter: str,
        value_column: str,
        unit: str,
    ) -> list[dict[str, Any]]:
        frame = pd.read_excel(path)
        result: list[dict[str, Any]] = []
        for row_number, row in enumerate(frame.to_dict(orient="records"), start=2):
            post_code = _int(row.get("Код_поста"))
            period = _month(row.get("Дата"))
            value = _float(row.get(value_column))
            if post_code is None or period is None or value is None:
                continue
            period_start, period_end, observation_date = period
            result.append(
                {
                    "post_code": post_code,
                    "parameter": parameter,
                    "value": value,
                    "unit": unit,
                    "period_start": period_start,
                    "period_end": period_end,
                    "observation_date": observation_date,
                    "source_row": row_number,
                    "source_file": path.name,
                    "basin": _text(row.get("Бассейн")),
                }
            )
        return result


def ensure_schema(config: DWHConfig | None = None) -> None:
    config = config or DWHConfig.from_env()
    DWHLoader(config).init_schema()
    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        conn.commit()


class HydroPostsIBBImporter:
    def __init__(self, config: DWHConfig | None = None):
        self.config = config or DWHConfig.from_env()
        self.ingestion = IngestionService()
        self.catalog = AssetCatalog()
        self.registry = EntityRegistry()
        self.semantic_store = SemanticStore()

    def preview(self, path: str | Path) -> dict[str, Any]:
        with HydroPostsIBBBundleReader(path) as reader:
            bundle = reader.read()
            stats = bundle.stats()
            discharge_dates = [row["observation_date"] for row in bundle.discharge_rows]
            level_dates = [row["observation_date"] for row in bundle.level_rows]
            stats.update(
                {
                    "discharge_period": (
                        [min(discharge_dates).isoformat(), max(discharge_dates).isoformat()]
                        if discharge_dates else None
                    ),
                    "level_period": (
                        [min(level_dates).isoformat(), max(level_dates).isoformat()]
                        if level_dates else None
                    ),
                    "station_codes_with_discharge": len({row["post_code"] for row in bundle.discharge_rows}),
                    "station_codes_with_level": len({row["post_code"] for row in bundle.level_rows}),
                }
            )
            return stats

    def import_bundle(self, path: str | Path) -> dict[str, Any]:
        ensure_schema(self.config)

        with HydroPostsIBBBundleReader(path) as reader:
            bundle = reader.read()
            asset_ids = self._ingest_source_files(bundle.files)
            entity_ids = self._sync_entity_registry(bundle.stations, asset_ids)
            semantic_stats = self._sync_station_semantics(
                bundle,
                asset_ids,
                entity_ids,
            )
            dwh_stats = self._load_dwh(bundle, asset_ids, entity_ids)
            result = bundle.stats()
            result.update(dwh_stats)
            result.update(semantic_stats)
            result["assets"] = asset_ids
            return result

    def _ingest_source_files(self, files: dict[str, Path]) -> dict[str, str]:
        existing = self.catalog.find_by_source(SOURCE_NAME)
        by_sha = {asset.sha256: asset for asset in existing if asset.sha256}
        result: dict[str, str] = {}
        loader = DWHLoader(self.config)

        for key, path in files.items():
            sha = calculate_sha256(path)
            asset = by_sha.get(sha)
            if asset is None:
                payload = self.ingestion.ingest_and_parse(
                    path,
                    source_name=SOURCE_NAME,
                    region_hint="Ili-Balkhash Basin",
                    extra_metadata={
                        "hydroposts_ibb_product": key,
                        "data_role": "master_data" if key not in {"discharge", "level"} else "historical_observation",
                        "scope": "Ili-Balkhash Basin",
                        "source_bundle": "HydroPosts_IBB",
                    },
                )
                asset = payload["asset"]
                by_sha[sha] = asset
            result[key] = asset.asset_id
            # Preserve source/document lineage in the DWH even though these
            # specialized rows are projected below instead of going through
            # CandidateFact -> CanonicalBuilder.
            loader.load_asset(asset.asset_id)

        return result

    def _find_existing_station_entity(self, post_code: int, canonical_name: str):
        normalized = normalized_entity_name(canonical_name)

        # 1) Official post code is the strongest identity key.
        for entity in self.registry.all():
            if entity.entity_type != "hydrological_station":
                continue
            metadata = entity.metadata or {}
            if _int(metadata.get("post_code")) == post_code:
                return entity

        # 2) Name fallback is allowed only for legacy entities that do NOT
        # already carry another official post code. Different Kazhydromet
        # post codes may legitimately have the same visible station name.
        for entity in self.registry.all():
            if entity.entity_type != "hydrological_station":
                continue
            if entity.normalized_name != normalized:
                continue

            metadata = entity.metadata or {}
            existing_post_code = _int(metadata.get("post_code"))
            if existing_post_code is None:
                return entity

        return None

    def _sync_entity_registry(
        self,
        stations: dict[int, dict[str, Any]],
        asset_ids: dict[str, str],
    ) -> dict[int, str]:
        result: dict[int, str] = {}
        master_asset = asset_ids.get("stations") or next(iter(asset_ids.values()))
        base_names = {
            post_code: _canonical_station_name(
                _text(row.get("water_object_name")),
                _text(row.get("station_name")),
                post_code,
            )
            for post_code, row in stations.items()
        }
        name_counts = Counter(
            normalized_entity_name(value) for value in base_names.values()
        )

        for post_code, row in sorted(stations.items()):
            base_name = base_names[post_code]
            canonical_name = (
                f"{base_name} (пост {post_code})"
                if name_counts[normalized_entity_name(base_name)] > 1
                else base_name
            )
            aliases = {
                alias.strip()
                for alias in row.get("aliases", [])
                if isinstance(alias, str) and alias.strip()
            }
            aliases.discard(canonical_name)

            metadata = {
                "post_code": post_code,
                "basin": row.get("basin"),
                "water_object_name": row.get("water_object_name"),
                "water_object_code": row.get("water_object_code"),
                "station_kind": row.get("station_kind"),
                "latitude": row.get("latitude"),
                "longitude": row.get("longitude"),
                "coordinate_crs": row.get("coordinate_crs"),
                "coordinate_source": row.get("coordinate_source"),
                "location_accuracy": "source_coordinate" if row.get("latitude") is not None else None,
                "source_type": SOURCE_NAME,
                "semantic_origin": "hydropost_registry",
            }
            metadata = {key: value for key, value in metadata.items() if value is not None}

            entity = self._find_existing_station_entity(post_code, canonical_name)
            if entity is None:
                entity = CanonicalEntity(
                    entity_id=_stable_entity_id(post_code),
                    entity_type="hydrological_station",
                    canonical_name=canonical_name,
                    normalized_name=normalized_entity_name(canonical_name),
                    region=None,
                    aliases=sorted(aliases),
                    source_refs=[
                        EntitySourceRef(
                            asset_id=master_asset,
                            source_name=SOURCE_NAME,
                            raw_name=canonical_name,
                            evidence_ids=[f"hydroposts_ibb:station:{post_code}"],
                        )
                    ],
                    metadata=metadata,
                )
                self.registry.entities[entity.entity_id] = entity
            else:
                if entity.canonical_name != canonical_name:
                    if entity.canonical_name not in entity.aliases:
                        entity.aliases.append(entity.canonical_name)
                    entity.canonical_name = canonical_name
                    entity.normalized_name = normalized_entity_name(canonical_name)
                for alias in aliases:
                    if alias != entity.canonical_name and alias not in entity.aliases:
                        entity.aliases.append(alias)
                entity.metadata.update(metadata)
                if not any(ref.asset_id == master_asset for ref in entity.source_refs):
                    entity.source_refs.append(
                        EntitySourceRef(
                            asset_id=master_asset,
                            source_name=SOURCE_NAME,
                            raw_name=canonical_name,
                            evidence_ids=[f"hydroposts_ibb:station:{post_code}"],
                        )
                    )

            result[post_code] = entity.entity_id

        self.registry._rebuild_lookup()
        self.registry.save()
        return result

    def _sync_station_semantics(
        self,
        bundle: BundleData,
        asset_ids: dict[str, str],
        entity_ids: dict[int, str],
    ) -> dict[str, int]:
        """Project only relations explicitly supported by HydroPosts_IBB."""
        relations = {
            item.relation_id: item
            for item in self.semantic_store.load_relations()
        }
        assertions = {
            item.assertion_id: item
            for item in self.semantic_store.load_assertions()
        }
        water_entities_created = 0
        station_water_relations = 0
        station_parameter_relations = 0
        master_asset = asset_ids.get("stations") or next(iter(asset_ids.values()))

        water_index: dict[tuple[str, str], CanonicalEntity] = {}
        for entity in self.registry.all():
            if entity.entity_type not in {"river", "lake", "reservoir"}:
                continue
            if (entity.metadata or {}).get("canonical_redirect_to"):
                continue
            for name in [entity.canonical_name, *entity.aliases]:
                key = _water_name_key(name)
                if key:
                    water_index[(entity.entity_type, key)] = entity

        def add_relation(
            subject_id: str,
            predicate: str,
            object_id: str,
            *,
            asset_id: str,
            evidence_id: str,
            source_text: str,
        ) -> bool:
            rid = relation_id(
                subject_entity_id=subject_id,
                predicate=predicate,
                object_entity_id=object_id,
            )
            created = rid not in relations
            relations[rid] = CanonicalRelation(
                relation_id=rid,
                subject_entity_id=subject_id,
                predicate=predicate,
                object_entity_id=object_id,
                metadata={
                    "semantic_origin": "hydropost_registry_explicit",
                    "source_name": SOURCE_NAME,
                    "source_backed": True,
                },
            )
            aid = assertion_id(
                relation_id_value=rid,
                asset_id=asset_id,
                source_name=SOURCE_NAME,
            )
            assertions[aid] = CanonicalAssertion(
                assertion_id=aid,
                relation_id=rid,
                asset_id=asset_id,
                source_name=SOURCE_NAME,
                evidence_ids=[evidence_id],
                confidence=1.0,
                extraction_method="hydropost_registry_explicit_field",
                source_text=source_text,
            )
            return created

        for post_code, row in sorted(bundle.stations.items()):
            water_name = _text(row.get("water_object_name"))
            if not water_name:
                continue
            entity_type = _water_entity_type(water_name, row.get("station_kind"))
            key = _water_name_key(water_name)
            reviewed_id = HYDROPOST_WATER_OBJECT_CANONICAL_IDS.get(
                int(row["water_object_code"])
                if row.get("water_object_code") is not None
                else -1
            )
            water = self.registry.entities.get(reviewed_id) if reviewed_id else None
            if water is None:
                water = water_index.get((entity_type, key))
            if water is None:
                water, created = self.registry.get_or_create(
                    raw_name=water_name,
                    identity_name=water_name,
                    entity_type=entity_type,
                    region=None,
                    asset_id=master_asset,
                    source_name=SOURCE_NAME,
                    evidence_ids=[f"hydroposts_ibb:water_object:{row.get('water_object_code') or key}"],
                    metadata_updates={
                        "water_object_code": row.get("water_object_code"),
                        "source_type": SOURCE_NAME,
                        "source_bundle": "HydroPosts_IBB",
                        "scope": "Ili-Balkhash Basin",
                        "semantic_origin": "hydropost_registry_water_object",
                    },
                )
                water_index[(entity_type, key)] = water
                water_entities_created += int(created)
            if add_relation(
                entity_ids[post_code],
                "LOCATED_ON",
                water.entity_id,
                asset_id=master_asset,
                evidence_id=f"hydroposts_ibb:station:{post_code}",
                source_text=f"{row.get('station_name') or post_code}: {water_name}",
            ):
                station_water_relations += 1

        observed_by_parameter = {
            "discharge": {row["post_code"] for row in bundle.discharge_rows},
            "water_level": {row["post_code"] for row in bundle.level_rows},
        }
        parameter_specs = {
            "discharge": ("Discharge", "discharge"),
            "water_level": ("Water Level", "water_level"),
        }
        for parameter_key, post_codes in observed_by_parameter.items():
            label, code = parameter_specs[parameter_key]
            parameter_asset = asset_ids.get(
                "discharge" if parameter_key == "discharge" else "level",
                master_asset,
            )
            parameter, _ = self.registry.get_or_create(
                raw_name=label,
                identity_name=label,
                entity_type="parameter",
                region=None,
                asset_id=parameter_asset,
                source_name=SOURCE_NAME,
                evidence_ids=[f"hydroposts_ibb:parameter:{code}"],
                metadata_updates={"parameter_code": code, "source_type": SOURCE_NAME},
            )
            for post_code in sorted(post_codes & entity_ids.keys()):
                if add_relation(
                    entity_ids[post_code],
                    "OBSERVES",
                    parameter.entity_id,
                    asset_id=parameter_asset,
                    evidence_id=f"hydroposts_ibb:station:{post_code}:{code}",
                    source_text=f"HydroPosts_IBB station {post_code} measures {label}",
                ):
                    station_parameter_relations += 1

        self.registry.save()
        self.semantic_store.save(
            relations=list(relations.values()),
            assertions=list(assertions.values()),
            stats={
                "operation": "hydropost_station_semantic_sync",
                "station_water_relations_created": station_water_relations,
                "station_parameter_relations_created": station_parameter_relations,
            },
        )
        return {
            "water_entities_created": water_entities_created,
            "station_water_relations_created": station_water_relations,
            "station_parameter_relations_created": station_parameter_relations,
        }

    def _load_dwh(
        self,
        bundle: BundleData,
        asset_ids: dict[str, str],
        entity_ids: dict[int, str],
    ) -> dict[str, int]:
        src_id = source_id(SOURCE_NAME)
        loaded_stations = 0
        loaded_observations = 0
        loaded_provenance = 0

        entity_map = {entity.entity_id: entity for entity in self.registry.all()}

        with connect(self.config) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO dim_source(
                            source_id, source_name, source_type, base_url, metadata, updated_at
                        ) VALUES (%s, %s, %s, NULL, %s::jsonb, NOW())
                        ON CONFLICT (source_id) DO UPDATE SET
                            source_name = EXCLUDED.source_name,
                            source_type = EXCLUDED.source_type,
                            metadata = EXCLUDED.metadata,
                            updated_at = NOW()
                        """,
                        (
                            src_id,
                            SOURCE_NAME,
                            SOURCE_TYPE,
                            _json({"scope": "Ili-Balkhash Basin", "bundle": "HydroPosts_IBB"}),
                        ),
                    )

                    for post_code, row in sorted(bundle.stations.items()):
                        entity_id = entity_ids[post_code]
                        entity = entity_map[entity_id]
                        cur.execute(
                            """
                            INSERT INTO dim_entity(
                                entity_id, entity_type, canonical_name, normalized_name,
                                region_id, status, metadata, updated_at
                            ) VALUES (%s, %s, %s, %s, NULL, %s, %s::jsonb, NOW())
                            ON CONFLICT (entity_id) DO UPDATE SET
                                entity_type = EXCLUDED.entity_type,
                                canonical_name = EXCLUDED.canonical_name,
                                normalized_name = EXCLUDED.normalized_name,
                                status = EXCLUDED.status,
                                metadata = EXCLUDED.metadata,
                                updated_at = NOW()
                            """,
                            (
                                entity.entity_id,
                                entity.entity_type,
                                entity.canonical_name,
                                entity.normalized_name,
                                entity.status,
                                _json(entity.metadata),
                            ),
                        )

                        alias_asset = asset_ids.get("stations")
                        for alias in sorted(set([entity.canonical_name, *entity.aliases])):
                            normalized_alias = normalized_entity_name(alias)
                            cur.execute(
                                """
                                INSERT INTO bridge_entity_alias(
                                    alias_id, entity_id, alias, normalized_alias,
                                    source_id, asset_id, metadata
                                ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
                                ON CONFLICT (alias_id) DO UPDATE SET
                                    alias = EXCLUDED.alias,
                                    normalized_alias = EXCLUDED.normalized_alias,
                                    metadata = EXCLUDED.metadata
                                """,
                                (
                                    alias_id(
                                        entity_id=entity.entity_id,
                                        normalized_alias=normalized_alias,
                                        asset_id=alias_asset,
                                    ),
                                    entity.entity_id,
                                    alias,
                                    normalized_alias,
                                    src_id,
                                    alias_asset,
                                    _json({"post_code": post_code}),
                                ),
                            )

                        cur.execute(
                            """
                            INSERT INTO dim_hydrological_station(
                                station_entity_id, post_code, basin,
                                water_object_name, water_object_code,
                                station_name, station_kind,
                                latitude, longitude, coordinate_crs,
                                coordinate_source, distance_from_mouth_km,
                                catchment_area_km2, water_surface_area_km2,
                                zero_mark_m, height_system,
                                opened_on, closed_on, changed_on,
                                station_status, affiliation,
                                source_name, metadata, updated_at
                            ) VALUES (
                                %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                                %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,NOW()
                            )
                            ON CONFLICT (station_entity_id) DO UPDATE SET
                                post_code = EXCLUDED.post_code,
                                basin = EXCLUDED.basin,
                                water_object_name = EXCLUDED.water_object_name,
                                water_object_code = EXCLUDED.water_object_code,
                                station_name = EXCLUDED.station_name,
                                station_kind = EXCLUDED.station_kind,
                                latitude = EXCLUDED.latitude,
                                longitude = EXCLUDED.longitude,
                                coordinate_crs = EXCLUDED.coordinate_crs,
                                coordinate_source = EXCLUDED.coordinate_source,
                                distance_from_mouth_km = EXCLUDED.distance_from_mouth_km,
                                catchment_area_km2 = EXCLUDED.catchment_area_km2,
                                water_surface_area_km2 = EXCLUDED.water_surface_area_km2,
                                zero_mark_m = EXCLUDED.zero_mark_m,
                                height_system = EXCLUDED.height_system,
                                opened_on = EXCLUDED.opened_on,
                                closed_on = EXCLUDED.closed_on,
                                changed_on = EXCLUDED.changed_on,
                                station_status = EXCLUDED.station_status,
                                affiliation = EXCLUDED.affiliation,
                                metadata = EXCLUDED.metadata,
                                updated_at = NOW()
                            """,
                            (
                                entity.entity_id,
                                post_code,
                                row.get("basin"),
                                row.get("water_object_name"),
                                row.get("water_object_code"),
                                row.get("station_name"),
                                row.get("station_kind"),
                                row.get("latitude"),
                                row.get("longitude"),
                                row.get("coordinate_crs"),
                                row.get("coordinate_source"),
                                row.get("distance_from_mouth_km"),
                                row.get("catchment_area_km2"),
                                row.get("water_surface_area_km2"),
                                row.get("zero_mark_m"),
                                row.get("height_system"),
                                row.get("opened_on"),
                                row.get("closed_on"),
                                row.get("changed_on"),
                                row.get("station_status"),
                                row.get("affiliation"),
                                SOURCE_NAME,
                                _json({
                                    "source_rows": row.get("source_rows", {}),
                                    "scope": "Ili-Balkhash Basin",
                                }),
                            ),
                        )
                        loaded_stations += 1

                    parameter_specs = {
                        "discharge": "m3/s",
                        "water_level": "cm",
                    }
                    for parameter, unit in parameter_specs.items():
                        cur.execute(
                            """
                            INSERT INTO dim_parameter(
                                parameter_id, domain, parameter_name,
                                canonical_unit, value_type, metadata
                            ) VALUES (%s, 'hydrology', %s, %s, 'numeric', %s::jsonb)
                            ON CONFLICT (parameter_id) DO UPDATE SET
                                domain = EXCLUDED.domain,
                                parameter_name = EXCLUDED.parameter_name,
                                canonical_unit = EXCLUDED.canonical_unit,
                                value_type = EXCLUDED.value_type,
                                metadata = EXCLUDED.metadata
                            """,
                            (
                                parameter_id("hydrology", parameter),
                                parameter,
                                unit,
                                _json({"source": SOURCE_NAME}),
                            ),
                        )

                    for row in [*bundle.discharge_rows, *bundle.level_rows]:
                        post_code = row["post_code"]
                        entity_id = entity_ids.get(post_code)
                        if entity_id is None:
                            continue
                        parameter = row["parameter"]
                        fact_id = _stable_fact_id(post_code, parameter, row["observation_date"])
                        metadata = {
                            "post_code": post_code,
                            "period_type": "month",
                            "period_start": row["period_start"].isoformat(),
                            "period_end": row["period_end"].isoformat(),
                            "aggregation": "source_monthly_value",
                            "source_file": row["source_file"],
                            "source_row": row["source_row"],
                            "unit_basis": "canonical_hydrology_schema",
                            "scope": "Ili-Balkhash Basin",
                        }
                        cur.execute(
                            """
                            INSERT INTO fact_observation(
                                canonical_fact_id, entity_id, parameter_id,
                                region_id, observation_date,
                                value_numeric, value_text, value_json,
                                unit, domain, canonical_metadata, updated_at
                            ) VALUES (
                                %s,%s,%s,NULL,%s,%s,NULL,NULL,%s,'hydrology',%s::jsonb,NOW()
                            )
                            ON CONFLICT (canonical_fact_id) DO UPDATE SET
                                entity_id = EXCLUDED.entity_id,
                                parameter_id = EXCLUDED.parameter_id,
                                observation_date = EXCLUDED.observation_date,
                                value_numeric = EXCLUDED.value_numeric,
                                unit = EXCLUDED.unit,
                                canonical_metadata = EXCLUDED.canonical_metadata,
                                updated_at = NOW()
                            """,
                            (
                                fact_id,
                                entity_id,
                                parameter_id("hydrology", parameter),
                                row["observation_date"],
                                row["value"],
                                row["unit"],
                                _json(metadata),
                            ),
                        )
                        loaded_observations += 1

                        asset_key = "discharge" if parameter == "discharge" else "level"
                        asset_id_value = asset_ids[asset_key]
                        evidence_id = (
                            f"hydroposts_ibb:{asset_key}:row:{row['source_row']}"
                        )
                        cur.execute(
                            """
                            INSERT INTO fact_provenance(
                                canonical_fact_id, asset_id, source_id,
                                evidence_id, validation_score, metadata
                            ) VALUES (%s,%s,%s,%s,1.0,%s::jsonb)
                            ON CONFLICT (canonical_fact_id, asset_id, evidence_id)
                            DO UPDATE SET
                                validation_score = EXCLUDED.validation_score,
                                metadata = EXCLUDED.metadata
                            """,
                            (
                                fact_id,
                                asset_id_value,
                                src_id,
                                evidence_id,
                                _json({
                                    "specialized_importer": "hydroposts_ibb",
                                    "source_file": row["source_file"],
                                    "source_row": row["source_row"],
                                }),
                            ),
                        )
                        loaded_provenance += 1

                conn.commit()
            except Exception:
                conn.rollback()
                raise

        return {
            "dwh_stations_upserted": loaded_stations,
            "dwh_observations_upserted": loaded_observations,
            "dwh_provenance_upserted": loaded_provenance,
        }
