"""Repeatable, idempotent DWH ingestion and readback verification for cleaned Balkhash-Alakol (KZ) water & energy archives.

Rules enforced:
1. Scope is strictly `balkhash-alakol-kz-v1` (Kazakhstan part of Balkhash-Alakol basin; China excluded),
   boundary_sha256 = `dd5f71f927ac475b4f8226d733472f6297193f067de0d42b5326269ea0513d51`.
2. Never overwrite or mutate existing `fact_observation` rows.
3. Preserve grain and semantic separation:
   - `fact_observation` (`domain='hydrology'`, `source_name='kazhydromet-annual-yearbook-native'`) receives ONLY the
     10,592 `SOURCE_ONLY_NUMERIC` daily Q/H observations (years 2001, 2004, 2005, 2008, 2010, 2011; zero overlap with
     any existing `(entity_id, parameter_id, observation_date)` in `fact_observation` and zero 2024+ HPP-overlap risk).
   - `fact_observation` (`domain='meteorology_climatology'`, `source_name='kazhydromet-persona-effective-v1'`) receives
     ONLY the 112 newly recovered climatological normals (`spr_temp_01`, `spr_precip_2_1`) for the 4 in-scope stations
     not previously covered under `kazhydromet-climate-reference-statistics`, after verifying 100% numeric equality on
     the 993 overlapping normals (leaving `kazhydromet-climate-reference-statistics` at 1,049 rows/proofs).
   - `fact_observation` (`domain='meteorology_period_statistics'`, `source_name='kazhydromet-persona-effective-v1'`)
     receives the 17,185 monthly/annual physical statistics (`04`, `07`, `ej_04`, `ej_07`; 17,047 numeric + 138 explicit
     `source_missing: true` with `value_numeric = NULL` and `observation_date = NULL`).
   - All multi-grain, spot-measurement, local-zero vs Baltic-datum lake/sector, seasonal phenology/flood event, symbol
     annotation, source qualification, cross-archive conflict, provider-error/null-widget, decadal, and subdaily archives
     are loaded into dedicated grain-isolated DWH tables with `dwh_overwrite_authorized = FALSE` on conflicts.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any

from sqlalchemy import MetaData, Table, create_engine, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import make_url


def Json(val: Any) -> Any:
    return val


def _text(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, (dict, list)):
        return json.dumps(val, ensure_ascii=False, sort_keys=True)
    return str(val)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "AI-For-Energy-parser"))

from src.dwh.ids import parameter_id, source_id

SCOPE_ID = "balkhash-alakol-kz-v1"
BOUNDARY_SHA256 = "dd5f71f927ac475b4f8226d733472f6297193f067de0d42b5326269ea0513d51"

ANNUAL_CATALOG_PATH = ROOT / "output/cleaning-20261119/annual/active-native-annual-catalog-v2/catalog.json"
PERSONA_MANIFEST_PATH = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/persona-effective-v1/manifest.json"
PROVIDER_ERRORS_PATH = ROOT / "output/ecodata-kazhydromet-closure-20261118/climate/provider-errors-final-v2.json"
DECADAL_MANIFEST_PATH = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/decadal/history-v1/manifest.json"
SUBDAILY_MANIFEST_PATH = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/subdaily/recipe-v2/manifest.json"
DEFAULT_OUTPUT_PATH = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/dwh-ingestion-20261120.json"

SRC_ANNUAL_NAME = "kazhydromet-annual-yearbook-native"
SRC_ANNUAL_URL = "https://www.kazhydromet.kz/"
SRC_PERSONA_NAME = "kazhydromet-persona-effective-v1"
SRC_PERSONA_URL = "http://ecodata.kz:3838/app_persona/"
SRC_DECADAL_NAME = "kazhydromet-decadal-history-v1"
SRC_DECADAL_URL = "http://ecodata.kz:3838/dm_climat_ru/"
SRC_SUBDAILY_NAME = "kazhydromet-subdaily-3h-v2"
SRC_SUBDAILY_URL = "http://ecodata.kz:3838/dm_climat_ru/"

HYDRO_UNITS = {"water_level": "cm", "discharge": "m3/s"}
CLIMATOLOGY_UNITS = {
    "air_temperature_climatological_mean": "degC",
    "precipitation_climatological_mean_sum": "mm",
}
PERIOD_STAT_UNITS = {
    "wind_speed_mean": "m/s",
    "wind_speed_source_maximum": "m/s",
    "precipitation_day_sum": "mm",
    "precipitation_night_sum": "mm",
    "precipitation_sum": "mm",
    "precipitation_maximum_daily": "mm",
    "precipitation_source_maximum": "mm",
}

EXPECTED_COUNTS = {
    "annual_source_only_numeric_observations": 10592,
    "persona_new_climatology_observations": 112,
    "persona_matching_existing_climatology": 993,
    "persona_period_statistics_observations": 17185,
    "persona_period_statistics_numeric": 17047,
    "persona_period_statistics_missing": 138,
    "total_new_fact_observations": 27889,
    "fact_archive_cleaning_catalog": 22,
    "fact_source_qualification_ledger": 1066,
    "fact_annual_source_symbol_annotation": 27515,
    "fact_cross_archive_conflict_ledger": 10070,
    "fact_provider_request_outcome": 3439,
    "fact_annual_water_temperature_staged": 359722,
    "fact_annual_measured_discharge_spot": 26443,
    "fact_annual_ice_snow_staged": 43200,
    "fact_annual_lake_level_staged": 55144,
    "fact_annual_hydrological_event_staged": 1580,
    "fact_climate_decadal_inventory": 81,
    "fact_climate_subdaily_inventory": 42,
}

DDL_STATEMENTS = """
CREATE TABLE IF NOT EXISTS fact_archive_cleaning_catalog (
    dataset_id TEXT PRIMARY KEY,
    archive_family TEXT NOT NULL,
    role TEXT NOT NULL,
    source_status TEXT NOT NULL,
    grain TEXT NOT NULL,
    unit TEXT,
    datum TEXT,
    record_count BIGINT NOT NULL,
    count_unit TEXT NOT NULL,
    manifest_path TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL,
    limitations JSONB NOT NULL,
    metadata JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_source_qualification_ledger (
    qualification_id TEXT PRIMARY KEY,
    qualification_type TEXT NOT NULL,
    source_year INTEGER,
    source_page INTEGER,
    station_code TEXT,
    parameter TEXT,
    status TEXT NOT NULL,
    source_sha256 TEXT,
    scope_id TEXT NOT NULL,
    dwh_overwrite_authorized BOOLEAN NOT NULL DEFAULT FALSE,
    payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_annual_source_symbol_annotation (
    candidate_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    station_code TEXT NOT NULL,
    parameter TEXT NOT NULL,
    observation_date DATE NOT NULL,
    condition_code TEXT NOT NULL,
    raw_value TEXT,
    value_numeric DOUBLE PRECISION,
    status TEXT NOT NULL,
    original_status TEXT NOT NULL,
    source_page INTEGER NOT NULL,
    source_sha256 TEXT NOT NULL,
    definition JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_cross_archive_conflict_ledger (
    candidate_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    comparison_status TEXT NOT NULL,
    conflict_classification TEXT NOT NULL,
    station_code TEXT NOT NULL,
    canonical_entity_id TEXT NOT NULL,
    parameter TEXT NOT NULL,
    unit TEXT NOT NULL,
    observation_date DATE NOT NULL,
    source_year INTEGER NOT NULL,
    source_page INTEGER NOT NULL,
    source_raw_value TEXT,
    source_value_numeric DOUBLE PRECISION,
    dwh_existing_values JSONB NOT NULL,
    source_flags JSONB NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL,
    dwh_overwrite_authorized BOOLEAN NOT NULL DEFAULT FALSE,
    metadata JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_provider_request_outcome (
    request_key TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    table_id TEXT NOT NULL,
    station_id TEXT,
    canonical_entity_id TEXT,
    status TEXT NOT NULL,
    freshness_proven BOOLEAN NOT NULL,
    normalization_included BOOLEAN NOT NULL,
    provider_blocked BOOLEAN NOT NULL,
    data_absence_proven BOOLEAN NOT NULL DEFAULT FALSE,
    source_rows INTEGER,
    request_inputs JSONB NOT NULL,
    provider_error_details JSONB,
    receipt JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_annual_water_temperature_staged (
    candidate_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    station_code TEXT NOT NULL,
    canonical_entity_id TEXT,
    identity_status TEXT NOT NULL,
    temporal_grain TEXT NOT NULL,
    statistic TEXT NOT NULL,
    period_start DATE,
    period_end DATE,
    parameter TEXT NOT NULL,
    unit TEXT NOT NULL,
    raw_value TEXT,
    value_numeric DOUBLE PRECISION,
    status TEXT NOT NULL,
    flags JSONB NOT NULL,
    source_year INTEGER NOT NULL,
    source_page INTEGER NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL,
    dwh_eligible BOOLEAN NOT NULL,
    metadata JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_annual_measured_discharge_spot (
    candidate_id TEXT PRIMARY KEY,
    station_code TEXT NOT NULL,
    canonical_entity_id TEXT NOT NULL,
    measurement_date DATE,
    measurement_time TEXT,
    measurement_number TEXT,
    temporal_basis TEXT NOT NULL,
    water_level_datum TEXT NOT NULL,
    measurement_method TEXT,
    measurement_conditions TEXT,
    discharge_m3_s DOUBLE PRECISION,
    water_level_cm DOUBLE PRECISION,
    river_width_m DOUBLE PRECISION,
    cross_section_area_m2 DOUBLE PRECISION,
    mean_depth_m DOUBLE PRECISION,
    maximum_depth_m DOUBLE PRECISION,
    mean_velocity_m_s DOUBLE PRECISION,
    maximum_velocity_m_s DOUBLE PRECISION,
    measurements JSONB NOT NULL,
    review_flags JSONB NOT NULL,
    source_year INTEGER NOT NULL,
    source_page INTEGER NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_annual_ice_snow_staged (
    candidate_id TEXT PRIMARY KEY,
    partition_kind TEXT NOT NULL,
    station_code TEXT NOT NULL,
    canonical_entity_id TEXT,
    canonical_identity_status TEXT NOT NULL,
    parameter TEXT NOT NULL,
    unit TEXT NOT NULL,
    source_year INTEGER NOT NULL,
    source_month INTEGER NOT NULL,
    source_nominal_day TEXT NOT NULL,
    observation_date DATE,
    temporal_grain TEXT NOT NULL,
    raw_value TEXT,
    value_numeric DOUBLE PRECISION,
    status TEXT NOT NULL,
    flags JSONB NOT NULL,
    source_page INTEGER NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_annual_lake_level_staged (
    candidate_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    record_family TEXT NOT NULL,
    station_code TEXT,
    source_waterbody_label TEXT,
    sector_label TEXT,
    canonical_entity_id TEXT,
    parent_waterbody_canonical_entity_id TEXT,
    spatial_statistic_scope TEXT NOT NULL,
    identity_status TEXT NOT NULL,
    observation_date DATE,
    period_start DATE,
    period_end DATE,
    statistic TEXT NOT NULL,
    parameter TEXT NOT NULL,
    unit TEXT NOT NULL,
    vertical_datum TEXT NOT NULL,
    datum_zero_m DOUBLE PRECISION,
    raw_value TEXT,
    value_numeric DOUBLE PRECISION,
    status TEXT NOT NULL,
    flags JSONB NOT NULL,
    source_year INTEGER NOT NULL,
    source_page INTEGER NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL,
    metadata JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_annual_hydrological_event_staged (
    candidate_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    event_family TEXT NOT NULL,
    station_code TEXT NOT NULL,
    station_label TEXT,
    canonical_entity_id TEXT,
    identity_status TEXT NOT NULL,
    source_year INTEGER NOT NULL,
    source_season TEXT,
    event_type TEXT,
    raw_dates JSONB NOT NULL,
    metrics JSONB NOT NULL,
    source_page INTEGER NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    dwh_eligible BOOLEAN NOT NULL,
    metadata JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_climate_decadal_inventory (
    request_id TEXT PRIMARY KEY,
    source_year INTEGER NOT NULL,
    table_id TEXT NOT NULL,
    status TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    actual_source_names JSONB NOT NULL,
    requested_names_without_rows JSONB NOT NULL,
    parameter_headers JSONB NOT NULL,
    raw_sha256 TEXT NOT NULL,
    proof_sha256 TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_climate_subdaily_inventory (
    station_code TEXT PRIMARY KEY,
    canonical_entity_id TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    source_path TEXT NOT NULL,
    raw_rows INTEGER NOT NULL,
    clean_rows INTEGER NOT NULL,
    quarantine_rows INTEGER NOT NULL,
    duplicate_rows INTEGER NOT NULL,
    conflict_keys INTEGER NOT NULL,
    actual_source_date_start DATE NOT NULL,
    actual_source_date_end DATE NOT NULL,
    time_basis TEXT NOT NULL,
    parameter_status_counts JSONB NOT NULL,
    category_code_counts JSONB NOT NULL,
    cell_status_counts JSONB NOT NULL,
    scope_id TEXT NOT NULL,
    boundary_sha256 TEXT NOT NULL
);
"""


def digest(path: Path) -> str:
    with Path(path).open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def iter_jsonl(path: Path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(str(val))
    except ValueError:
        return None


def classify_annual_conflict(row: dict[str, Any]) -> str:
    comp = row["comparison"]
    if comp == "SOURCE_UNPARSED_REQUIRES_REVIEW":
        return "SOURCE_UNPARSED_TOKEN_PRESERVED"
    if comp in ("SOURCE_MISSING_DWH_NUMERIC", "SOURCE_ONLY_MISSING"):
        return "SOURCE_MISSING_VS_DWH"
    year = int(row["source_year"])
    code = str(row["station_code"])
    if comp == "NUMERIC_DIFFERS":
        if year == 2024:
            return "PUBLISHED_2024_RECALCULATION_OR_INTERPOLATION"
        if year == 2018 and code == "14257":
            return "UPSTREAM_ECODATA_COLUMN_OR_ROW_SHIFT"
        if year == 2023 and code == "14369":
            return "STATION_14369_DEC2023_STEP_DIFFERENCE"
        if (year, code) in {(2015, "13180"), (2017, "14369"), (2021, "14254")}:
            return "UPSTREAM_ECODATA_SCALING_OR_COLON_PARSE_ERROR"
        return "ISOLATED_TRANSCRIPTION_DIFFERENCE"
    if comp == "SOURCE_NUMERIC_DWH_MISSING":
        if year == 2018 and code == "14257":
            return "UPSTREAM_ECODATA_COLUMN_OR_ROW_SHIFT"
        return "ISOLATED_TRANSCRIPTION_DIFFERENCE"
    return comp


def annual_doc_id(sha256: str) -> str:
    return f"asset_kazhydromet_annual_pdf_{sha256}"


def persona_doc_id(sha256: str) -> str:
    return f"asset_kazhydromet_persona_v1_{sha256}"


def decadal_doc_id(sha256: str) -> str:
    return f"asset_kazhydromet_decadal_v1_{sha256}"


def subdaily_doc_id(sha256: str) -> str:
    return f"asset_kazhydromet_subdaily_v2_{sha256}"


def annual_observation_payload(row: dict[str, Any], hydro_params: dict[str, str], dataset_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    if row["comparison"] != "SOURCE_ONLY_NUMERIC":
        raise ValueError(f"Only SOURCE_ONLY_NUMERIC annual rows can enter fact_observation, got {row['comparison']}")
    param = row["parameter"]
    unit = row["unit"]
    if param not in HYDRO_UNITS or unit != HYDRO_UNITS[param]:
        raise ValueError(f"Unexpected hydrology parameter/unit: {param} / {unit}")
    val = float(row["value"])
    if not math.isfinite(val):
        raise ValueError("Nonfinite annual observation value")
    day = date.fromisoformat(row["date"])
    if day.year >= 2024:
        raise ValueError(f"Unexpected 2024+ SOURCE_ONLY_NUMERIC date: {day}")
    code = str(row["station_code"])
    fact_key = f"{SRC_ANNUAL_NAME}|{code}|{param}|{day.isoformat()}"
    cid = "fact_kazhydromet_annual_" + hashlib.sha256(fact_key.encode("utf-8")).hexdigest()
    payload = {
        "canonical_fact_id": cid,
        "entity_id": row["canonical_entity_id"],
        "parameter_id": hydro_params[param],
        "observation_date": day,
        "value_numeric": val,
        "unit": unit,
        "domain": "hydrology",
        "canonical_metadata": {
            "source_name": SRC_ANNUAL_NAME,
            "source_url": row["source_url"],
            "source_station_code": code,
            "source_value": row["raw_value"],
            "source_flags": row.get("flags") or [],
            "source_year": int(row["source_year"]),
            "source_page": int(row["source_page"]),
            "source_table": row.get("source_table"),
            "candidate_id": row["candidate_id"],
            "cleaning_dataset_id": dataset_id,
            "datum_basis": row.get("datum_basis"),
            "temporal_basis": row.get("temporal_basis"),
            "station_identity_basis": row.get("station_identity_basis"),
            "scope_id": SCOPE_ID,
            "boundary_sha256": BOUNDARY_SHA256,
            "aggregation": "SOURCE_PUBLISHED_DAILY_SERIES",
            "validation_status": "SOURCE_PUBLISHED_ANNUAL_YEARBOOK_VERIFIED",
        },
    }
    proof = {
        "canonical_fact_id": cid,
        "asset_id": annual_doc_id(row["source_sha256"]),
        "source_id": source_id(SRC_ANNUAL_NAME),
        "evidence_id": f"annual_pdf:{row['source_year']}:p{row['source_page']}:{code}:{param}:{day.isoformat()}",
        "validation_score": None,
        "metadata": {
            "source_url": row["source_url"],
            "source_sha256": row["source_sha256"],
            "source_year": int(row["source_year"]),
            "source_page": int(row["source_page"]),
            "candidate_id": row["candidate_id"],
            "cell_bbox": row.get("cell_bbox"),
            "cleaning_dataset_id": dataset_id,
        },
    }
    return payload, proof


def persona_climatology_payload(row: dict[str, Any], clim_params: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    param = row["parameter_id"]
    unit = row["unit"]
    if param not in CLIMATOLOGY_UNITS or unit != CLIMATOLOGY_UNITS[param]:
        raise ValueError(f"Unexpected climatology parameter/unit: {param} / {unit}")
    val = float(row["value_numeric"])
    if not math.isfinite(val):
        raise ValueError("Nonfinite climatology value")
    code = str(row["station_id"])
    agg = str(row["aggregation_period"])
    ref_period = str((row.get("period") or {}).get("reference_period") or "STATION_OPENING_THROUGH_2020_VARIABLE_HISTORY")
    fact_key = f"{SRC_PERSONA_NAME}|{code}|{param}|{agg}|{ref_period}"
    cid = "fact_kazhydromet_persona_normals_" + hashlib.sha256(fact_key.encode("utf-8")).hexdigest()
    payload = {
        "canonical_fact_id": cid,
        "entity_id": row["entity_id"],
        "parameter_id": clim_params[param],
        "observation_date": None,
        "value_numeric": val,
        "unit": unit,
        "domain": "meteorology_climatology",
        "canonical_metadata": {
            "source": SRC_PERSONA_NAME,
            "source_name": SRC_PERSONA_NAME,
            "station_code": code,
            "statistical_period": ref_period,
            "aggregation_period": agg,
            "source_table_id": row["table_id"],
            "source_value": row["raw_value"],
            "source_header": row.get("source_header"),
            "request_inputs": row.get("request_inputs"),
            "freshness_status": row.get("freshness_status"),
            "identity_basis": row.get("identity_basis"),
            "semantics_basis": row.get("semantics_basis"),
            "scope_id": SCOPE_ID,
            "boundary_sha256": BOUNDARY_SHA256,
            "no_daily_date_assigned": True,
        },
    }
    proof = {
        "canonical_fact_id": cid,
        "asset_id": persona_doc_id(row["source_sha256"]),
        "source_id": source_id(SRC_PERSONA_NAME),
        "evidence_id": f"persona:{row['table_id']}:{code}:{agg}:{row['key']}",
        "validation_score": None,
        "metadata": {
            "source_sha256": row["source_sha256"],
            "source_path": row["source_path"],
            "record_key": row["key"],
            "row_index": row["row_index"],
            "column_index": row["column_index"],
        },
    }
    return payload, proof


def persona_period_stat_payload(row: dict[str, Any], period_params: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    param = row["parameter_id"]
    unit = row["unit"]
    if param not in PERIOD_STAT_UNITS or unit != PERIOD_STAT_UNITS[param]:
        raise ValueError(f"Unexpected period stat parameter/unit: {param} / {unit}")
    missing = bool(row.get("missing"))
    if missing:
        val = None
    else:
        val = float(row["value_numeric"])
        if not math.isfinite(val):
            raise ValueError("Nonfinite period statistic value")
    code = str(row["station_id"])
    period = row.get("period") or {}
    p_start = period.get("period_start")
    p_end = period.get("period_end")
    grain = period.get("temporal_grain")
    if not p_start or not p_end or grain not in ("calendar_month", "calendar_year"):
        raise ValueError(f"Invalid period metadata on persona period stat: {period}")
    cid = "fact_kazhydromet_persona_period_" + row["key"]
    payload = {
        "canonical_fact_id": cid,
        "entity_id": row["entity_id"],
        "parameter_id": period_params[param],
        "observation_date": None,
        "value_numeric": val,
        "unit": unit,
        "domain": "meteorology_period_statistics",
        "canonical_metadata": {
            "source_name": SRC_PERSONA_NAME,
            "source_url": SRC_PERSONA_URL,
            "station_code": code,
            "table_id": row["table_id"],
            "temporal_grain": grain,
            "period_start": p_start,
            "period_end": p_end,
            "period_basis": period.get("period_basis"),
            "aggregation_period": row.get("aggregation_period"),
            "source_value": row.get("raw_value"),
            "source_missing": missing,
            "source_header": row.get("source_header"),
            "request_inputs": row.get("request_inputs"),
            "freshness_status": row.get("freshness_status"),
            "time_basis": row.get("time_basis"),
            "identity_basis": row.get("identity_basis"),
            "semantics_basis": row.get("semantics_basis"),
            "record_key": row["key"],
            "scope_id": SCOPE_ID,
            "boundary_sha256": BOUNDARY_SHA256,
            "no_daily_date_assigned": True,
        },
    }
    proof = {
        "canonical_fact_id": cid,
        "asset_id": persona_doc_id(row["source_sha256"]),
        "source_id": source_id(SRC_PERSONA_NAME),
        "evidence_id": f"persona:{row['table_id']}:{code}:{p_start}:{p_end}:{param}:{row['key']}",
        "validation_score": None,
        "metadata": {
            "source_sha256": row["source_sha256"],
            "source_path": row["source_path"],
            "record_key": row["key"],
            "row_index": row["row_index"],
            "column_index": row["column_index"],
        },
    }
    return payload, proof


def immutable_one(connection, table: Table, row: dict[str, Any], key: str) -> int:
    existing = connection.execute(select(table).where(table.c[key] == row[key])).mappings().first()
    if existing:
        if any(existing[k] != v for k, v in row.items()):
            raise ValueError(f"Immutable {table.name} conflict on {key}={row[key]}")
        return 0
    connection.execute(table.insert(), row)
    return 1


def prepare_bundle(existing_normals_keys: dict[tuple[str, str, str], float] | None = None) -> dict[str, Any]:
    annual_cat = read_json(ANNUAL_CATALOG_PATH)
    persona_man = read_json(PERSONA_MANIFEST_PATH)
    provider_errs = read_json(PROVIDER_ERRORS_PATH)
    decadal_man = read_json(DECADAL_MANIFEST_PATH)
    subdaily_man = read_json(SUBDAILY_MANIFEST_PATH)

    if annual_cat["scope_id"] != SCOPE_ID or annual_cat["boundary_sha256"] != BOUNDARY_SHA256:
        raise ValueError("Annual catalog scope/boundary mismatch")
    if persona_man["scope_id"] != SCOPE_ID or persona_man["boundary_sha256"] != BOUNDARY_SHA256:
        raise ValueError("Persona manifest scope/boundary mismatch")
    if subdaily_man["scope_id"] != SCOPE_ID:
        raise ValueError("Subdaily manifest scope mismatch")

    # 1. Documents
    annual_docs = []
    for book in annual_cat["source_books"]:
        pdf = book["raw_pdf"]
        annual_docs.append({
            "asset_id": annual_doc_id(pdf["sha256"]),
            "source_id": source_id(SRC_ANNUAL_NAME),
            "original_filename": Path(pdf["path"]).name,
            "source_url": book["source_url"],
            "detected_format": "pdf",
            "detected_mime_type": "application/pdf",
            "sha256": pdf["sha256"],
            "bronze_path": pdf["path"],
            "metadata": {
                "publication_year": book["publication_year"],
                "pdf_pages": book["pdf_pages"],
                "native_text_path": book["native_text"]["path"],
                "native_text_sha256": book["native_text"]["sha256"],
                "scope_id": SCOPE_ID,
                "boundary_sha256": BOUNDARY_SHA256,
            },
        })

    decadal_docs = []
    decadal_raw_shas: dict[str, dict[str, str]] = {}
    for sp in decadal_man["source_proofs"]:
        p = Path(sp["path"])
        if p.parent.name == "raw" and p.name.endswith(".json") and not p.name.endswith(".proof.json"):
            req_id = p.stem
            decadal_raw_shas.setdefault(req_id, {})["raw_sha256"] = sp["sha256"]
            rel_path = p.resolve().relative_to(ROOT.resolve()).as_posix() if p.is_absolute() else p.as_posix()
            decadal_docs.append({
                "asset_id": decadal_doc_id(sp["sha256"]),
                "source_id": source_id(SRC_DECADAL_NAME),
                "original_filename": p.name,
                "source_url": SRC_DECADAL_URL,
                "detected_format": "json",
                "detected_mime_type": "application/json",
                "sha256": sp["sha256"],
                "bronze_path": rel_path,
                "metadata": {"request_id": req_id, "scope_id": SCOPE_ID, "boundary_sha256": BOUNDARY_SHA256},
            })
        elif p.parent.name == "raw" and p.name.endswith(".json.proof.json"):
            req_id = p.name[: -len(".json.proof.json")]
            decadal_raw_shas.setdefault(req_id, {})["proof_sha256"] = sp["sha256"]

    subdaily_docs = []
    for sp in subdaily_man["raw_source_proofs"]:
        p = Path(sp["path"])
        code = p.name.split("-")[0]
        rel_path = p.resolve().relative_to(ROOT.resolve()).as_posix() if p.is_absolute() else p.as_posix()
        subdaily_docs.append({
            "asset_id": subdaily_doc_id(sp["sha256"]),
            "source_id": source_id(SRC_SUBDAILY_NAME),
            "original_filename": p.name,
            "source_url": SRC_SUBDAILY_URL,
            "detected_format": "xlsx",
            "detected_mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "sha256": sp["sha256"],
            "bronze_path": rel_path,
            "metadata": {
                "station_code": code,
                "proof_sha256": sp["proof_sha256"],
                "scope_id": SCOPE_ID,
                "boundary_sha256": BOUNDARY_SHA256,
            },
        })

    # 2. Annual differences -> 10,592 SOURCE_ONLY_NUMERIC + 10,070 conflict ledger rows
    diff_specs = [
        ("v3", ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual-v3-dwh-comparison.differences.jsonl"),
        ("daily-footnote-supplement-v2", ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual-footnote-v2-dwh-comparison.differences.jsonl"),
        ("daily-format-supplements-v2", ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual-format-supplements-dwh-comparison.differences.jsonl"),
    ]
    annual_source_only_rows: list[tuple[str, dict[str, Any]]] = []
    conflict_ledger_rows: list[tuple] = []
    for ds_id, dpath in diff_specs:
        for r in iter_jsonl(dpath):
            if r["comparison"] == "SOURCE_ONLY_NUMERIC":
                annual_source_only_rows.append((ds_id, r))
            else:
                classification = classify_annual_conflict(r)
                conflict_ledger_rows.append((
                    r["candidate_id"],
                    ds_id,
                    r["comparison"],
                    classification,
                    str(r["station_code"]),
                    r["canonical_entity_id"],
                    r["parameter"],
                    r["unit"],
                    date.fromisoformat(r["date"]),
                    int(r["source_year"]),
                    int(r["source_page"]),
                    r.get("raw_value"),
                    float(r["value"]) if r.get("value") is not None else None,
                    Json(r.get("dwh_values") or []),
                    Json(r.get("flags") or []),
                    r["source_sha256"],
                    SCOPE_ID,
                    BOUNDARY_SHA256,
                    False,
                    Json({
                        "source_table": r.get("source_table"),
                        "source_url": r.get("source_url"),
                        "header_text": r.get("header_text"),
                        "station_identity_basis": r.get("station_identity_basis"),
                    }),
                ))

    # 3. Persona physical observations -> 112 new normals + 993 matching normals + 17,185 period statistics
    if existing_normals_keys is None:
        import csv

        csv_path = ROOT / "output/basin-coverage/geoai-20261117/kazhydromet-climate/climate-reference-statistics.csv"
        existing_normals_keys = {}
        with csv_path.open(encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                k = (f"ent_kazhydromet_meteo_{row['station_id']}", row["parameter_id"], row["period"])
                existing_normals_keys[k] = float(row["value"])

    persona_obs_path = PERSONA_MANIFEST_PATH.parent / "physical-observations.jsonl"
    persona_docs_by_sha: dict[str, dict[str, Any]] = {}
    persona_new_normals: list[dict[str, Any]] = []
    persona_matching_normals = 0
    persona_period_stats: list[dict[str, Any]] = []
    persona_period_numeric = 0
    persona_period_missing = 0

    for r in iter_jsonl(persona_obs_path):
        sha256 = r["source_sha256"]
        if sha256 not in persona_docs_by_sha:
            p = Path(r["source_path"])
            rel_path = p.resolve().relative_to(ROOT.resolve()).as_posix() if p.is_absolute() else p.as_posix()
            persona_docs_by_sha[sha256] = {
                "asset_id": persona_doc_id(sha256),
                "source_id": source_id(SRC_PERSONA_NAME),
                "original_filename": p.name,
                "source_url": SRC_PERSONA_URL,
                "detected_format": "json",
                "detected_mime_type": "application/json",
                "sha256": sha256,
                "bronze_path": rel_path,
                "metadata": {
                    "table_id": r["table_id"],
                    "scope_id": SCOPE_ID,
                    "boundary_sha256": BOUNDARY_SHA256,
                },
            }
        if r["table_id"] in ("spr_temp_01", "spr_precip_2_1"):
            k = (r["entity_id"], r["parameter_id"], r["aggregation_period"])
            if k in existing_normals_keys:
                if abs(existing_normals_keys[k] - float(r["value_numeric"])) > 1e-9:
                    raise ValueError(f"Climatology normal value conflict on {k}")
                persona_matching_normals += 1
            else:
                persona_new_normals.append(r)
        else:
            persona_period_stats.append(r)
            if r.get("missing"):
                persona_period_missing += 1
            else:
                persona_period_numeric += 1

    # 4. Catalog table rows (22 datasets)
    catalog_rows: list[tuple] = []
    for ds in annual_cat["datasets"]:
        mp = Path(ds["active_manifest"]["path"])
        if "measured-discharge-v4/" in ds["active_manifest"]["path"]:
            mp_alt = Path(ds["active_manifest"]["path"].replace("measured-discharge-v4/", "measured-discharge-v4-readable/"))
            if mp_alt.exists():
                mp = mp_alt
        if digest(ROOT / mp) != ds["active_manifest"]["sha256"]:
            raise ValueError(f"Manifest SHA mismatch for {ds['id']}")
        catalog_rows.append((
            _text(ds["id"]),
            "kazhydromet_annual_yearbook_native",
            _text(ds["role"]),
            _text(ds["source_status"]),
            _text(ds["grain"]),
            _text(ds.get("unit")),
            _text(ds.get("datum")),
            int(ds["count"]),
            _text(ds["count_unit"]),
            _text(ds["active_manifest"]["path"]),
            _text(ds["active_manifest"]["sha256"]),
            SCOPE_ID,
            BOUNDARY_SHA256,
            Json(ds.get("limitations") or []),
            Json({
                "flags": ds.get("flags"),
                "source_count_details": ds.get("source_count_details"),
                "dwh_write": ds.get("dwh_write"),
            }),
        ))
    catalog_rows.append((
        "persona-effective-v1",
        "kazhydromet_persona_climate_cadastre",
        "active_effective_request_ledger_and_fresh_physical_normalization",
        persona_man["status"],
        "calendar_month_calendar_year_and_historical_reference_normals",
        "degC_mm_m_per_s",
        "not_applicable",
        int(persona_man["counts"]["physical_records"]),
        "physical_observations",
        PERSONA_MANIFEST_PATH.relative_to(ROOT).as_posix(),
        digest(PERSONA_MANIFEST_PATH),
        SCOPE_ID,
        BOUNDARY_SHA256,
        Json(persona_man["limitations"]),
        Json(persona_man["counts"]),
    ))
    catalog_rows.append((
        "dm-climat-native-decadal-v1",
        "kazhydromet_dm_climat_decadal",
        "active_decadal_meteorological_source_staging",
        decadal_man["status"],
        "decadal_and_monthly_table_slots",
        "source_native_including_unresolved_grad",
        "not_applicable",
        int(decadal_man["unique_source_cells"]),
        "unique_source_cells",
        DECADAL_MANIFEST_PATH.relative_to(ROOT).as_posix(),
        digest(DECADAL_MANIFEST_PATH),
        SCOPE_ID,
        BOUNDARY_SHA256,
        Json(decadal_man["limitations"]),
        Json(decadal_man["counts"]),
    ))
    catalog_rows.append((
        "dm-climat-subdaily-3h-v2",
        "kazhydromet_dm_climat_subdaily",
        "active_subdaily_3h_meteorological_source_staging",
        subdaily_man["status"],
        "subdaily_8_terms_per_day_unknown_timezone",
        "source_native_mixed_numeric_and_category_codes",
        "not_applicable",
        int(subdaily_man["totals"]["clean_rows"]),
        "subdaily_station_term_rows",
        SUBDAILY_MANIFEST_PATH.relative_to(ROOT).as_posix(),
        digest(SUBDAILY_MANIFEST_PATH),
        SCOPE_ID,
        BOUNDARY_SHA256,
        Json(subdaily_man["limitations"]),
        Json({
            "totals": subdaily_man["totals"],
            "cell_status_counts_by_row_partition": subdaily_man["cell_status_counts_by_row_partition"],
        }),
    ))

    # 5. Source qualification ledger (1,066 rows)
    qual_rows: list[tuple] = []
    sq_map = read_json(ROOT / "output/cleaning-20261119/annual/source-qualification-map.json")
    for idx, entry in enumerate(sq_map["entries"]):
        qid = f"sq_map_entry:{entry['year']}:{entry['station_code']}:{entry['parameter']}:{idx}"
        qual_rows.append((
            qid,
            "SOURCE_QUALIFICATION_MAP_ENTRY",
            int(entry["year"]),
            int(entry["source_page"]),
            str(entry["station_code"]),
            entry["parameter"],
            entry["qualification"],
            entry["source_sha256"],
            SCOPE_ID,
            False,
            Json(entry),
        ))
    for idx, finding in enumerate(sq_map.get("additional_findings", [])):
        qid = f"sq_map_finding:{finding['year']}:{finding['station_code']}:{finding['parameter']}:{idx}"
        qual_rows.append((
            qid,
            "SOURCE_QUALIFICATION_ADDITIONAL_FINDING",
            int(finding["year"]),
            None,
            str(finding["station_code"]),
            finding["parameter"],
            finding["status"],
            None,
            SCOPE_ID,
            False,
            Json(finding),
        ))
    scr = read_json(ROOT / "output/cleaning-20261119/annual/source-conflict-review.json")
    for idx, sample in enumerate(scr["samples"]):
        qid = f"source_conflict_review:{sample['source_year']}:p{sample['source_page']}:{sample['station_code']}:{sample['parameter']}:{sample['date']}"
        qual_rows.append((
            qid,
            "VISUAL_PDF_VS_DWH_CONFLICT_REVIEW",
            int(sample["source_year"]),
            int(sample["source_page"]),
            str(sample["station_code"]),
            sample["parameter"],
            sample["status"],
            sample["source_sha256"],
            SCOPE_ID,
            False,
            Json(sample),
        ))
    omq = read_json(ROOT / "output/cleaning-20261119/annual/ordinal-marker-qualification-v1/candidate-page-qualification.json")
    for idx, item in enumerate(omq):
        qid = f"ordinal_marker_page:{item['source_year']}:p{item['source_page']}:{item['station_code']}:{item['parameter']}:{idx}"
        qual_rows.append((
            qid,
            "ORDINAL_MARKER_PAGE_QUALIFICATION",
            int(item["source_year"]),
            int(item["source_page"]),
            str(item["station_code"]),
            item["parameter"],
            item["status"],
            item["source_sha256"],
            SCOPE_ID,
            False,
            Json(item),
        ))
    notes = read_json(ROOT / "output/cleaning-20261119/annual/station-note-index-v1/note-index.json")
    for item in notes:
        qid = f"station_note:{item['note_id']}"
        qual_rows.append((
            qid,
            "STATION_NOTE_INDEX",
            int(item["source_year"]),
            None,
            None,
            item["parameter"],
            item["status"],
            item["source_sha256"],
            SCOPE_ID,
            False,
            Json(item),
        ))
    note_links = read_json(ROOT / "output/cleaning-20261119/annual/station-note-index-v1/station-note-links.json")
    for idx, item in enumerate(note_links):
        qid = f"station_note_link:{item['note_id']}:p{item['source_page']}:{item['station_code']}:{idx}"
        qual_rows.append((
            qid,
            "STATION_NOTE_PAGE_LINK",
            int(item["source_year"]),
            int(item["source_page"]),
            str(item["station_code"]),
            item["parameter"],
            "LINKED_TO_CANDIDATE_PAGE",
            item["source_sha256"],
            SCOPE_ID,
            False,
            Json(item),
        ))
    for sym_ds, sym_dir in [
        ("annual-source-symbols-v2", ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual-source-symbols-v2"),
        ("annual-source-symbols-footnote-v1", ROOT / "output/ecodata-kazhydromet-closure-20261119/annual-source-symbols-footnote-v1"),
        ("annual-source-symbols-format-v1", ROOT / "output/ecodata-kazhydromet-closure-20261119/annual-source-symbols-format-v1"),
    ]:
        actual_dir = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119" / sym_ds
        sman = read_json(actual_dir / "manifest.json")
        qual_rows.append((
            f"symbol_edition_manifest:{sym_ds}",
            "SOURCE_SYMBOL_LEGEND_MANIFEST",
            None,
            None,
            None,
            None,
            sman.get("status", "VERIFIED"),
            digest(actual_dir / "manifest.json"),
            SCOPE_ID,
            False,
            Json(sman),
        ))

    # 6. Symbol annotations (27,515 rows)
    symbol_rows: list[tuple] = []
    for sym_ds in ("annual-source-symbols-v2", "annual-source-symbols-footnote-v1", "annual-source-symbols-format-v1"):
        spath = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119" / sym_ds / "source-condition-annotations.jsonl"
        for r in iter_jsonl(spath):
            symbol_rows.append((
                r["candidate_id"],
                sym_ds,
                str(r["station_code"]),
                r["parameter"],
                date.fromisoformat(r["date"]),
                r["condition_code"],
                r.get("raw_value"),
                float(r["value_numeric"]) if r.get("value_numeric") is not None else None,
                r["status"],
                r["original_status"],
                int(r["source_page"]),
                r["source_sha256"],
                Json(r.get("definition") or {}),
            ))

    # 7. Provider request outcomes (3,439 rows including 4 blocked)
    blocked_by_id = {b["request"]["id"]: b for b in provider_errs.get("blocked_requests", [])}
    provider_outcome_rows: list[tuple] = []
    for r in iter_jsonl(PERSONA_MANIFEST_PATH.parent / "effective-requests.jsonl"):
        req = r["request"]
        req_id = req["id"]
        b_info = blocked_by_id.get(req_id) or r.get("provider_blocked")
        rcpt = r.get("receipt") or {}
        provider_outcome_rows.append((
            r["key"],
            req_id,
            req["table"],
            req.get("station_id"),
            req.get("canonical_entity_id"),
            r["status"],
            bool(r["freshness_proven"]),
            bool(r["normalization_included"]),
            bool(r["provider_blocked"]),
            False,
            rcpt.get("rows") if isinstance(rcpt.get("rows"), int) else None,
            Json(req.get("inputs") or {}),
            Json(b_info) if b_info else None,
            Json(rcpt),
        ))

    # 8. Water & shore temperature staged (359,722 rows)
    water_temp_rows: list[tuple] = []
    wt_base = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual"
    for r in iter_jsonl(wt_base / "water-temperature-v4/temperature-candidates.jsonl.gz"):
        water_temp_rows.append((
            r["candidate_id"],
            "water-temperature-v4",
            str(r["station_code"]),
            r.get("canonical_entity_id"),
            "CANONICAL_STATION_VERIFIED",
            r["temporal_grain"],
            r["statistic"],
            parse_iso_date(r.get("period_start")),
            parse_iso_date(r.get("period_end")),
            r["parameter"],
            r["unit"],
            r.get("raw_value"),
            float(r["value"]) if r.get("value") is not None else None,
            r["status"],
            Json(r.get("flags") or []),
            int(r["source_year"]),
            int(r["source_page"]),
            r["source_sha256"],
            SCOPE_ID,
            BOUNDARY_SHA256,
            bool(r.get("dwh_eligible")),
            Json({"source_block_label": r.get("source_block_label"), "review_gate": r.get("review_gate")}),
        ))
    for part_file in ("shore-temperature-candidates.jsonl.gz", "identity-quarantine.jsonl.gz"):
        for r in iter_jsonl(wt_base / "shore-temperature-v3" / part_file):
            water_temp_rows.append((
                r["candidate_id"],
                "shore-temperature-v3",
                str(r["station_code"]),
                r.get("canonical_entity_id"),
                r.get("canonical_identity_status") or "IDENTITY_QUARANTINE",
                r["temporal_grain"],
                r["statistic"],
                parse_iso_date(r.get("period_start")),
                parse_iso_date(r.get("period_end")),
                r["parameter"],
                r["unit"],
                r.get("raw_value"),
                float(r["value"]) if r.get("value") is not None else None,
                r["status"],
                Json(r.get("flags") or []),
                int(r["publication_year"]),
                int(r["source_page"]),
                r["source_sha256"],
                SCOPE_ID,
                BOUNDARY_SHA256,
                bool(r.get("dwh_eligible")),
                Json({"source_section_label": r.get("source_section_label"), "data_year": r.get("data_year")}),
            ))
    for part_file in ("native-shore-candidates.jsonl.gz", "source-layout-placeholders.jsonl.gz"):
        for r in iter_jsonl(wt_base / "shore-registry-supplement-v3" / part_file):
            water_temp_rows.append((
                r["candidate_id"],
                "shore-registry-supplement-v3",
                str(r.get("provider_station_code") or r.get("source_ordinal") or ""),
                r.get("canonical_entity_id"),
                r.get("identity_status") or "UNMAPPED",
                r["temporal_grain"],
                r["statistic"],
                parse_iso_date(r.get("period_start")),
                parse_iso_date(r.get("period_end")),
                r["parameter"],
                r["unit"],
                r.get("raw_value"),
                float(r["value"]) if r.get("value") is not None else None,
                r["status"],
                Json(r.get("flags") or []),
                int(r["publication_year"]),
                int(r["source_page"]),
                r["source_sha256"],
                SCOPE_ID,
                BOUNDARY_SHA256,
                bool(r.get("dwh_eligible")),
                Json({
                    "source_section_label": r.get("source_section_label"),
                    "calendar_review_reason": r.get("calendar_review_reason"),
                    "data_year": r.get("data_year"),
                }),
            ))

    # 9. Measured discharge spot (26,443 rows)
    md_path = wt_base / "measured-discharge-v4-readable/measurements.jsonl.gz"
    if not md_path.exists():
        md_path = wt_base / "measured-discharge-v4/measurements.jsonl.gz"
    spot_discharge_rows: list[tuple] = []
    for r in iter_jsonl(md_path):
        m = r.get("measurements") or {}
        def _mval(key: str) -> float | None:
            cell = m.get(key) or {}
            v = cell.get("value")
            return float(v) if v is not None else None
        spot_discharge_rows.append((
            r["candidate_id"],
            str(r["station_code"]),
            r["canonical_entity_id"],
            parse_iso_date(r.get("date")),
            r.get("time"),
            str(r.get("measurement_number") or ""),
            r["temporal_basis"],
            r["water_level_datum"],
            r.get("measurement_method"),
            r.get("measurement_conditions"),
            _mval("discharge"),
            _mval("water_level"),
            _mval("river_width"),
            _mval("cross_section_area"),
            _mval("mean_depth"),
            _mval("maximum_depth"),
            _mval("mean_velocity"),
            _mval("maximum_velocity"),
            Json(m),
            Json(r.get("review_flags") or []),
            int(r["source_year"]),
            int(r["source_page"]),
            r["source_sha256"],
            SCOPE_ID,
            BOUNDARY_SHA256,
        ))

    # 10. Ice & snow thickness staged (43,200 rows)
    ice_snow_rows: list[tuple] = []
    for part_kind, part_file in (("CANONICAL_MAPPED", "ice-snow-candidates.jsonl.gz"), ("IDENTITY_QUARANTINE", "identity-quarantine.jsonl.gz")):
        for r in iter_jsonl(wt_base / "ice-snow-v4" / part_file):
            ice_snow_rows.append((
                r["candidate_id"],
                part_kind,
                str(r["station_code"]),
                r.get("canonical_entity_id"),
                r.get("canonical_identity_status") or part_kind,
                r["parameter"],
                r["unit"],
                int(r["source_year"]),
                int(r["source_month"]),
                str(r["source_nominal_day"]),
                parse_iso_date(r.get("observation_date")),
                r["temporal_grain"],
                r.get("raw_value"),
                float(r["value"]) if r.get("value") is not None else None,
                r["status"],
                Json(r.get("flags") or []),
                int(r["source_page"]),
                r["source_sha256"],
                SCOPE_ID,
                BOUNDARY_SHA256,
            ))

    # 11. Lake levels staged (51,869 daily local-zero + 3,275 mean/extreme Baltic = 55,144 rows)
    lake_alias_map: dict[str, dict[str, Any]] = {}
    for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-post-alias-v1/candidate-identity-supplement.jsonl"):
        lake_alias_map[r["candidate_id"]] = r

    lake_mean_id_map: dict[str, dict[str, Any]] = {}
    for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-mean-identity-v1/candidate-identity-supplement.jsonl"):
        lake_mean_id_map[r["candidate_id"]] = r

    lake_level_rows: list[tuple] = []
    for part_file in ("daily-candidates.jsonl.gz", "unmapped-source-candidates.jsonl.gz"):
        for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-levels-v4" / part_file):
            cid = r["candidate_id"]
            sup = lake_alias_map.get(cid)
            can_id = r.get("canonical_entity_id") or (sup.get("canonical_entity_id") if sup else None)
            id_status = "ALIAS_SUPPLEMENT_VERIFIED" if (sup and can_id) else r.get("canonical_identity_status", "UNMAPPED")
            lake_level_rows.append((
                cid,
                "lake-levels-v4",
                "DAILY_STATION_LOCAL_DATUM_LEVEL_CM",
                str(r.get("station_code") or ""),
                None,
                None,
                can_id,
                None,
                "STATION_GAUGE_POINT",
                id_status,
                parse_iso_date(r.get("date")),
                None,
                None,
                "daily",
                r["parameter"],
                r["unit"],
                r.get("datum_basis") or "LOCAL_STATION_ZERO",
                float(r["datum_zero_m"]) if r.get("datum_zero_m") is not None else None,
                r.get("raw_value"),
                float(r["value"]) if r.get("value") is not None else None,
                r["status"],
                Json(r.get("flags") or []),
                int(r["source_year"]),
                int(r["source_page"]),
                r["source_sha256"],
                SCOPE_ID,
                BOUNDARY_SHA256,
                Json({"header_text": r.get("header_text"), "datum_system": r.get("datum_system")}),
            ))

    for ds_id, lpath in (
        ("lake-mean-levels-v4", ROOT / "output/cleaning-20261119/annual/lake-mean-levels-v4/source-candidates.jsonl"),
        ("lake-mean-2007-manual-v1", ROOT / "output/cleaning-20261119/annual/lake-mean-2007-manual-v1/source-candidates.jsonl"),
    ):
        for r in iter_jsonl(lpath):
            cid = r["candidate_id"]
            sup = lake_mean_id_map.get(cid) or {}
            can_id = sup.get("canonical_entity_id") if "canonical_entity_id" in sup else r.get("canonical_entity_id")
            parent_id = sup.get("parent_waterbody_canonical_entity_id")
            sp_scope = sup.get("spatial_statistic_scope") or ("WATERBODY_SECTOR" if r.get("sector_label") else "WHOLE_WATERBODY")
            id_status = sup.get("identity_status") or r.get("canonical_identity_status") or "WATERBODY_LEVEL_STATISTIC"
            lake_level_rows.append((
                cid,
                ds_id,
                "WATERBODY_MEAN_AND_EXTREME_BALTIC_LEVEL_M",
                str(r.get("station_id") or r.get("waterbody_source_code") or ""),
                r.get("source_waterbody_label"),
                r.get("sector_label"),
                can_id,
                parent_id,
                sp_scope,
                id_status,
                parse_iso_date(r.get("date")),
                parse_iso_date(r.get("period_start")),
                parse_iso_date(r.get("period_end")),
                str(r.get("statistic") or ""),
                r["parameter"],
                r["unit"],
                r.get("vertical_datum") or "SOURCE_BALTIC_SYSTEM",
                None,
                r.get("raw_value"),
                float(r["value"]) if r.get("value") is not None else None,
                r.get("status") or r.get("cell_status") or "NUMERIC",
                Json(r.get("flags") or []),
                int(r["source_year"]),
                int(r["source_page"]),
                r["source_sha256"],
                SCOPE_ID,
                BOUNDARY_SHA256,
                Json({"data_year": r.get("data_year"), "source_table": r.get("source_table")}),
            ))

    # 12. Hydrological events & phenology staged (838 flood + 123 lake phenology + 619 river phenology = 1,580 rows)
    flood_id_map: dict[str, dict[str, Any]] = {}
    for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/flood-identity-v2/candidate-identity-supplement.jsonl"):
        flood_id_map[r["candidate_id"]] = r

    event_rows: list[tuple] = []
    for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/flood-events-v3/source-events.jsonl"):
        cid = r["candidate_id"]
        sup = flood_id_map.get(cid) or {}
        can_id = sup.get("canonical_entity_id")
        id_status = sup.get("identity_status") or "UNQUALIFIED"
        event_rows.append((
            cid,
            "flood-events-v3",
            "FLOOD_AND_HIGH_WATER_EXTREME_EVENT",
            str(r["station_code"]),
            r.get("station_label"),
            can_id,
            id_status,
            int(r["source_year"]),
            None,
            r.get("event_type"),
            Json({
                "start_date_raw": r.get("start_date_raw"),
                "peak_date_raw": r.get("peak_date_raw"),
                "end_date_raw": r.get("end_date_raw"),
                "date_status": r.get("date_status"),
            }),
            Json({
                "duration_days": r.get("duration_days"),
                "peak_discharge": r.get("peak_discharge"),
                "peak_discharge_unit": r.get("peak_discharge_unit"),
                "source_event_label": r.get("source_event_label"),
            }),
            int(r["source_page"]),
            r["source_sha256"],
            SCOPE_ID,
            bool(sup.get("dwh_eligible", r.get("dwh_eligible", False))),
            Json({"source_cells": r.get("source_cells"), "registry_label": sup.get("registry_label")}),
        ))

    for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/lake-phenology-v2/source-phenology.jsonl"):
        event_rows.append((
            r["candidate_id"],
            "lake-phenology-v2",
            "LAKE_ICE_PHENOLOGY",
            str(r.get("station_code") or r.get("source_registry_candidate_code") or ""),
            r.get("station_label"),
            r.get("canonical_entity_id"),
            r.get("source_identity_status") or "IDENTITY_REVIEW_REQUIRED",
            int(r["source_year"]),
            r.get("source_season"),
            "lake_ice_regime",
            Json({
                "ice_formation_date_raw": r.get("ice_formation_date_raw"),
                "ice_cover_start_date_raw": r.get("ice_cover_start_date_raw"),
                "ice_breakup_start_date_raw": r.get("ice_breakup_start_date_raw"),
                "ice_cover_end_date_raw": r.get("ice_cover_end_date_raw"),
                "ice_free_date_raw": r.get("ice_free_date_raw"),
                "date_status": r.get("date_status"),
            }),
            Json({
                "autumn_ice_duration_days": r.get("autumn_ice_duration_days"),
                "ice_cover_duration_days": r.get("ice_cover_duration_days"),
                "spring_ice_duration_days": r.get("spring_ice_duration_days"),
                "all_ice_duration_days": r.get("all_ice_duration_days"),
                "ice_free_duration_days": r.get("ice_free_duration_days"),
                "duration_unit": r.get("duration_unit"),
            }),
            int(r["source_page"]),
            r["source_sha256"],
            SCOPE_ID,
            bool(r.get("dwh_eligible", False)),
            Json({"source_table": r.get("source_table"), "season_status": r.get("season_status")}),
        ))

    for r in iter_jsonl(ROOT / "output/cleaning-20261119/annual/river-phenology-v2/source-phenology.jsonl"):
        event_rows.append((
            r["candidate_id"],
            "river-phenology-v2",
            "RIVER_ICE_PHENOLOGY",
            str(r["station_code"]),
            r.get("station_label"),
            r.get("canonical_entity_id"),
            "CANONICAL_STATION_VERIFIED" if r.get("canonical_entity_id") else "IDENTITY_REVIEW_REQUIRED",
            int(r["source_year"]),
            r.get("source_season"),
            r.get("source_form"),
            Json({"fields": r.get("fields"), "multiple_events_policy": r.get("multiple_events_policy")}),
            Json({"datum_status": r.get("datum_status"), "season_status": r.get("season_status")}),
            int(r["source_page"]),
            r["source_sha256"],
            SCOPE_ID,
            bool(r.get("dwh_eligible", False)),
            Json({"source_table": r.get("source_table")}),
        ))

    # 13. Decadal inventory (81 rows) & Subdaily inventory (42 rows)
    dec_inv = read_json(DECADAL_MANIFEST_PATH.parent / "source-inventory.json")
    dec_hdrs = read_json(DECADAL_MANIFEST_PATH.parent / "parameter-source-headers.json")
    decadal_rows: list[tuple] = []
    for item in dec_inv:
        req_id = item["request_id"]
        yr_str, tbl_id = req_id.split("-", 1)
        shas = decadal_raw_shas[req_id]
        decadal_rows.append((
            req_id,
            int(yr_str),
            tbl_id,
            item["status"],
            int(item["rows"]),
            Json(item.get("actual_source_names") or []),
            Json(item.get("requested_names_without_rows") or []),
            Json(dec_hdrs.get(tbl_id) or {}),
            shas["raw_sha256"],
            shas["proof_sha256"],
            SCOPE_ID,
            BOUNDARY_SHA256,
        ))

    subdaily_rows: list[tuple] = []
    for sm in subdaily_man["station_manifests"]:
        sm_path = Path(sm["path"])
        if digest(sm_path) != sm["sha256"]:
            raise ValueError(f"Subdaily station manifest SHA mismatch: {sm_path}")
        sdata = read_json(sm_path)
        sp = Path(sdata["source_path"])
        rel_sp = sp.resolve().relative_to(ROOT.resolve()).as_posix() if sp.is_absolute() else sp.as_posix()
        subdaily_rows.append((
            str(sdata["station_code"]),
            sdata["canonical_entity_id"],
            sdata["source_sha256"],
            rel_sp,
            int(sdata["raw_rows"]),
            int(sdata["clean_rows"]),
            int(sdata["quarantine_rows"]),
            int(sdata["duplicate_rows"]),
            int(sdata["conflict_keys"]),
            date.fromisoformat(sdata["actual_source_date_range"][0]),
            date.fromisoformat(sdata["actual_source_date_range"][1]),
            "UNKNOWN_SOURCE_TIME_BASIS",
            Json(sdata.get("parameter_status_counts") or {}),
            Json(sdata.get("category_code_counts") or {}),
            Json(sdata.get("cell_status_counts_by_row_partition") or {}),
            SCOPE_ID,
            BOUNDARY_SHA256,
        ))

    actual_counts = {
        "annual_source_only_numeric_observations": len(annual_source_only_rows),
        "persona_new_climatology_observations": len(persona_new_normals),
        "persona_matching_existing_climatology": persona_matching_normals,
        "persona_period_statistics_observations": len(persona_period_stats),
        "persona_period_statistics_numeric": persona_period_numeric,
        "persona_period_statistics_missing": persona_period_missing,
        "total_new_fact_observations": len(annual_source_only_rows) + len(persona_new_normals) + len(persona_period_stats),
        "fact_archive_cleaning_catalog": len(catalog_rows),
        "fact_source_qualification_ledger": len(qual_rows),
        "fact_annual_source_symbol_annotation": len(symbol_rows),
        "fact_cross_archive_conflict_ledger": len(conflict_ledger_rows),
        "fact_provider_request_outcome": len(provider_outcome_rows),
        "fact_annual_water_temperature_staged": len(water_temp_rows),
        "fact_annual_measured_discharge_spot": len(spot_discharge_rows),
        "fact_annual_ice_snow_staged": len(ice_snow_rows),
        "fact_annual_lake_level_staged": len(lake_level_rows),
        "fact_annual_hydrological_event_staged": len(event_rows),
        "fact_climate_decadal_inventory": len(decadal_rows),
        "fact_climate_subdaily_inventory": len(subdaily_rows),
    }
    if actual_counts != EXPECTED_COUNTS:
        raise ValueError(f"Prepared counts mismatch:\nActual:   {actual_counts}\nExpected: {EXPECTED_COUNTS}")

    return {
        "counts": actual_counts,
        "annual_docs": annual_docs,
        "persona_docs": list(persona_docs_by_sha.values()),
        "decadal_docs": decadal_docs,
        "subdaily_docs": subdaily_docs,
        "annual_source_only_rows": annual_source_only_rows,
        "persona_new_normals": persona_new_normals,
        "persona_period_stats": persona_period_stats,
        "catalog_rows": catalog_rows,
        "qual_rows": qual_rows,
        "symbol_rows": symbol_rows,
        "conflict_ledger_rows": conflict_ledger_rows,
        "provider_outcome_rows": provider_outcome_rows,
        "water_temp_rows": water_temp_rows,
        "spot_discharge_rows": spot_discharge_rows,
        "ice_snow_rows": ice_snow_rows,
        "lake_level_rows": lake_level_rows,
        "event_rows": event_rows,
        "decadal_rows": decadal_rows,
        "subdaily_rows": subdaily_rows,
        "manifest_proofs": {
            "annual_catalog_sha256": digest(ANNUAL_CATALOG_PATH),
            "persona_manifest_sha256": digest(PERSONA_MANIFEST_PATH),
            "provider_errors_sha256": digest(PROVIDER_ERRORS_PATH),
            "decadal_manifest_sha256": digest(DECADAL_MANIFEST_PATH),
            "subdaily_manifest_sha256": digest(SUBDAILY_MANIFEST_PATH),
        },
    }


def _bulk_insert_on_conflict_do_nothing(conn, metadata: MetaData, table_name: str, columns: list[str], rows: list[tuple], pk_col: str, page_size: int = 1000) -> int:
    if not rows:
        return 0
    before = int(conn.execute(text(f"SELECT count(*) FROM {table_name}")).scalar_one())
    tbl = Table(table_name, metadata, autoload_with=conn)
    json_cols = {c.name for c in tbl.columns if "JSON" in str(c.type).upper()}
    text_cols = {c.name for c in tbl.columns if any(t in str(c.type).upper() for t in ("TEXT", "VARCHAR", "CHAR"))}
    for start in range(0, len(rows), page_size):
        chunk = []
        for r in rows[start : start + page_size]:
            d = dict(zip(columns, r))
            for k in text_cols:
                if k in d and d[k] is not None and not isinstance(d[k], str):
                    d[k] = _text(d[k])
            chunk.append(d)
        stmt = pg_insert(tbl).values(chunk).on_conflict_do_nothing(index_elements=[pk_col])
        conn.execute(stmt)
    after = int(conn.execute(text(f"SELECT count(*) FROM {table_name}")).scalar_one())
    return after - before


def ingest_into_db(conn) -> dict[str, Any]:
    conn.execute(text(DDL_STATEMENTS))

    existing_normals = {
        (r[0], r[1], r[2]): float(r[3])
        for r in conn.execute(text("""
            SELECT f.entity_id, p.parameter_name, f.canonical_metadata->>'aggregation_period', f.value_numeric
            FROM fact_observation f JOIN dim_parameter p USING(parameter_id)
            WHERE f.domain='meteorology_climatology'
              AND f.canonical_metadata->>'source'='kazhydromet-climate-reference-statistics'
        """)).fetchall()
    }
    if len(existing_normals) != 1049:
        raise ValueError(f"Expected 1049 existing kazhydromet-climate-reference-statistics normals, found {len(existing_normals)}")

    bundle = prepare_bundle(existing_normals_keys=existing_normals)

    metadata = MetaData()
    tables = {
        n: Table(n, metadata, autoload_with=conn)
        for n in ["dim_source", "dim_document", "dim_entity", "dim_parameter", "fact_observation", "fact_provenance"]
    }

    # 1. Register sources
    sources = [
        {
            "source_id": source_id(SRC_ANNUAL_NAME),
            "source_name": SRC_ANNUAL_NAME,
            "source_type": "official_hydrological_yearbook_pdf",
            "base_url": SRC_ANNUAL_URL,
            "metadata": {"publisher": "RSE Kazhydromet", "scope_id": SCOPE_ID, "boundary_sha256": BOUNDARY_SHA256},
        },
        {
            "source_id": source_id(SRC_PERSONA_NAME),
            "source_name": SRC_PERSONA_NAME,
            "source_type": "official_public_climatological_and_monthly_archive",
            "base_url": SRC_PERSONA_URL,
            "metadata": {"publisher": "RSE Kazhydromet", "scope_id": SCOPE_ID, "boundary_sha256": BOUNDARY_SHA256},
        },
        {
            "source_id": source_id(SRC_DECADAL_NAME),
            "source_name": SRC_DECADAL_NAME,
            "source_type": "official_public_decadal_meteorological_archive",
            "base_url": SRC_DECADAL_URL,
            "metadata": {"publisher": "RSE Kazhydromet", "scope_id": SCOPE_ID, "boundary_sha256": BOUNDARY_SHA256},
        },
        {
            "source_id": source_id(SRC_SUBDAILY_NAME),
            "source_name": SRC_SUBDAILY_NAME,
            "source_type": "official_public_subdaily_meteorological_archive",
            "base_url": SRC_SUBDAILY_URL,
            "metadata": {"publisher": "RSE Kazhydromet", "scope_id": SCOPE_ID, "boundary_sha256": BOUNDARY_SHA256},
        },
    ]
    inserted_sources = sum(immutable_one(conn, tables["dim_source"], s, "source_id") for s in sources)

    # 2. Register documents
    all_docs = bundle["annual_docs"] + bundle["persona_docs"] + bundle["decadal_docs"] + bundle["subdaily_docs"]
    inserted_docs = sum(immutable_one(conn, tables["dim_document"], d, "asset_id") for d in all_docs)

    # 3. Resolve / register parameters
    t_param = tables["dim_parameter"]
    hydro_params: dict[str, str] = {}
    for pname, unit in HYDRO_UNITS.items():
        row = conn.execute(select(t_param).where(t_param.c.domain == "hydrology", t_param.c.parameter_name == pname)).mappings().one()
        if row["canonical_unit"] != unit:
            raise ValueError(f"Hydrology parameter unit mismatch for {pname}")
        hydro_params[pname] = row["parameter_id"]

    clim_params: dict[str, str] = {}
    for pname, unit in CLIMATOLOGY_UNITS.items():
        row = conn.execute(select(t_param).where(t_param.c.domain == "meteorology_climatology", t_param.c.parameter_name == pname)).mappings().one()
        if row["canonical_unit"] != unit:
            raise ValueError(f"Climatology parameter unit mismatch for {pname}")
        clim_params[pname] = row["parameter_id"]

    period_params: dict[str, str] = {}
    inserted_params = 0
    for pname, unit in PERIOD_STAT_UNITS.items():
        pid = parameter_id("meteorology_period_statistics", pname)
        inserted_params += immutable_one(
            conn,
            t_param,
            {
                "parameter_id": pid,
                "domain": "meteorology_period_statistics",
                "parameter_name": pname,
                "canonical_unit": unit,
                "value_type": "numeric",
                "metadata": {"source": SRC_PERSONA_NAME, "temporal_grain": "calendar_month_or_year"},
            },
            "parameter_id",
        )
        period_params[pname] = pid

    # 4. Build fact_observation & fact_provenance payloads
    obs_batch: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for ds_id, r in bundle["annual_source_only_rows"]:
        obs_batch.append(annual_observation_payload(r, hydro_params, ds_id))
    for r in bundle["persona_new_normals"]:
        obs_batch.append(persona_climatology_payload(r, clim_params))
    for r in bundle["persona_period_stats"]:
        obs_batch.append(persona_period_stat_payload(r, period_params))

    if len(obs_batch) != EXPECTED_COUNTS["total_new_fact_observations"]:
        raise ValueError(f"Expected {EXPECTED_COUNTS['total_new_fact_observations']} observation payloads, built {len(obs_batch)}")

    # Verify zero overlap on dated observations with non-annual sources before insert
    annual_check_payload = [
        {
            "cid": p["canonical_fact_id"],
            "entity": p["entity_id"],
            "param": p["parameter_id"],
            "day": p["observation_date"].isoformat(),
        }
        for p, _ in obs_batch
        if p["observation_date"] is not None
    ]
    foreign_overlap = conn.execute(
        text("""
            WITH incoming AS (
                SELECT * FROM jsonb_to_recordset(CAST(:payload AS jsonb))
                AS i(cid text, entity text, param text, day date)
            )
            SELECT count(*) FROM incoming i
            JOIN fact_observation f
              ON f.entity_id = i.entity
             AND f.parameter_id = i.param
             AND f.observation_date = i.day
             AND f.canonical_fact_id <> i.cid
        """),
        {"payload": json.dumps(annual_check_payload)},
    ).scalar_one()
    if int(foreign_overlap) != 0:
        raise ValueError(f"Refusing to overwrite or duplicate existing dated DWH observations: {foreign_overlap} overlaps found")

    t_fact = tables["fact_observation"]
    t_prov = tables["fact_provenance"]
    inserted_obs = 0
    existing_obs_count = 0
    inserted_prov = 0

    for start in range(0, len(obs_batch), 3000):
        chunk = obs_batch[start : start + 3000]
        ids = [p["canonical_fact_id"] for p, _ in chunk]
        existing_facts = {
            r["canonical_fact_id"]: r
            for r in conn.execute(select(t_fact).where(t_fact.c.canonical_fact_id.in_(ids))).mappings()
        }
        existing_provs = {
            (r["canonical_fact_id"], r["asset_id"], r["evidence_id"]): r
            for r in conn.execute(select(t_prov).where(t_prov.c.canonical_fact_id.in_(ids))).mappings()
        }
        add_facts = []
        add_provs = []
        for payload, proof in chunk:
            fid = payload["canonical_fact_id"]
            if fid in existing_facts:
                old = existing_facts[fid]
                if any(old[k] != v for k, v in payload.items()) or old.get("value_text") is not None or old.get("value_json") is not None:
                    raise ValueError(f"Immutable fact_observation conflict on {fid}")
                existing_obs_count += 1
            else:
                add_facts.append(payload)
                existing_facts[fid] = payload
            pk = (fid, proof["asset_id"], proof["evidence_id"])
            if pk in existing_provs:
                old_p = existing_provs[pk]
                if any(old_p[k] != v for k, v in proof.items()):
                    raise ValueError(f"Immutable fact_provenance conflict on {pk}")
            else:
                add_provs.append(proof)
                existing_provs[pk] = proof
        if add_facts:
            conn.execute(t_fact.insert(), add_facts)
        if add_provs:
            conn.execute(t_prov.insert(), add_provs)
        inserted_obs += len(add_facts)
        inserted_prov += len(add_provs)

    # 5. Bulk insert into dedicated grain-separated & audit tables
    staged_inserts = {
        "fact_archive_cleaning_catalog": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_archive_cleaning_catalog",
            ["dataset_id", "archive_family", "role", "source_status", "grain", "unit", "datum", "record_count", "count_unit", "manifest_path", "manifest_sha256", "scope_id", "boundary_sha256", "limitations", "metadata"],
            bundle["catalog_rows"],
            "dataset_id",
        ),
        "fact_source_qualification_ledger": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_source_qualification_ledger",
            ["qualification_id", "qualification_type", "source_year", "source_page", "station_code", "parameter", "status", "source_sha256", "scope_id", "dwh_overwrite_authorized", "payload"],
            bundle["qual_rows"],
            "qualification_id",
        ),
        "fact_annual_source_symbol_annotation": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_annual_source_symbol_annotation",
            ["candidate_id", "dataset_id", "station_code", "parameter", "observation_date", "condition_code", "raw_value", "value_numeric", "status", "original_status", "source_page", "source_sha256", "definition"],
            bundle["symbol_rows"],
            "candidate_id",
        ),
        "fact_cross_archive_conflict_ledger": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_cross_archive_conflict_ledger",
            ["candidate_id", "dataset_id", "comparison_status", "conflict_classification", "station_code", "canonical_entity_id", "parameter", "unit", "observation_date", "source_year", "source_page", "source_raw_value", "source_value_numeric", "dwh_existing_values", "source_flags", "source_sha256", "scope_id", "boundary_sha256", "dwh_overwrite_authorized", "metadata"],
            bundle["conflict_ledger_rows"],
            "candidate_id",
        ),
        "fact_provider_request_outcome": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_provider_request_outcome",
            ["request_key", "request_id", "table_id", "station_id", "canonical_entity_id", "status", "freshness_proven", "normalization_included", "provider_blocked", "data_absence_proven", "source_rows", "request_inputs", "provider_error_details", "receipt"],
            bundle["provider_outcome_rows"],
            "request_key",
        ),
        "fact_annual_water_temperature_staged": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_annual_water_temperature_staged",
            ["candidate_id", "dataset_id", "station_code", "canonical_entity_id", "identity_status", "temporal_grain", "statistic", "period_start", "period_end", "parameter", "unit", "raw_value", "value_numeric", "status", "flags", "source_year", "source_page", "source_sha256", "scope_id", "boundary_sha256", "dwh_eligible", "metadata"],
            bundle["water_temp_rows"],
            "candidate_id",
        ),
        "fact_annual_measured_discharge_spot": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_annual_measured_discharge_spot",
            ["candidate_id", "station_code", "canonical_entity_id", "measurement_date", "measurement_time", "measurement_number", "temporal_basis", "water_level_datum", "measurement_method", "measurement_conditions", "discharge_m3_s", "water_level_cm", "river_width_m", "cross_section_area_m2", "mean_depth_m", "maximum_depth_m", "mean_velocity_m_s", "maximum_velocity_m_s", "measurements", "review_flags", "source_year", "source_page", "source_sha256", "scope_id", "boundary_sha256"],
            bundle["spot_discharge_rows"],
            "candidate_id",
        ),
        "fact_annual_ice_snow_staged": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_annual_ice_snow_staged",
            ["candidate_id", "partition_kind", "station_code", "canonical_entity_id", "canonical_identity_status", "parameter", "unit", "source_year", "source_month", "source_nominal_day", "observation_date", "temporal_grain", "raw_value", "value_numeric", "status", "flags", "source_page", "source_sha256", "scope_id", "boundary_sha256"],
            bundle["ice_snow_rows"],
            "candidate_id",
        ),
        "fact_annual_lake_level_staged": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_annual_lake_level_staged",
            ["candidate_id", "dataset_id", "record_family", "station_code", "source_waterbody_label", "sector_label", "canonical_entity_id", "parent_waterbody_canonical_entity_id", "spatial_statistic_scope", "identity_status", "observation_date", "period_start", "period_end", "statistic", "parameter", "unit", "vertical_datum", "datum_zero_m", "raw_value", "value_numeric", "status", "flags", "source_year", "source_page", "source_sha256", "scope_id", "boundary_sha256", "metadata"],
            bundle["lake_level_rows"],
            "candidate_id",
        ),
        "fact_annual_hydrological_event_staged": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_annual_hydrological_event_staged",
            ["candidate_id", "dataset_id", "event_family", "station_code", "station_label", "canonical_entity_id", "identity_status", "source_year", "source_season", "event_type", "raw_dates", "metrics", "source_page", "source_sha256", "scope_id", "dwh_eligible", "metadata"],
            bundle["event_rows"],
            "candidate_id",
        ),
        "fact_climate_decadal_inventory": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_climate_decadal_inventory",
            ["request_id", "source_year", "table_id", "status", "row_count", "actual_source_names", "requested_names_without_rows", "parameter_headers", "raw_sha256", "proof_sha256", "scope_id", "boundary_sha256"],
            bundle["decadal_rows"],
            "request_id",
        ),
        "fact_climate_subdaily_inventory": _bulk_insert_on_conflict_do_nothing(
            conn, metadata,
            "fact_climate_subdaily_inventory",
            ["station_code", "canonical_entity_id", "source_sha256", "source_path", "raw_rows", "clean_rows", "quarantine_rows", "duplicate_rows", "conflict_keys", "actual_source_date_start", "actual_source_date_end", "time_basis", "parameter_status_counts", "category_code_counts", "cell_status_counts", "scope_id", "boundary_sha256"],
            bundle["subdaily_rows"],
            "station_code",
        ),
    }

    return {
        "inserted_sources": inserted_sources,
        "inserted_documents": inserted_docs,
        "inserted_parameters": inserted_params,
        "inserted_observations": inserted_obs,
        "existing_observations": existing_obs_count,
        "inserted_provenance": inserted_prov,
        "staged_table_inserts": staged_inserts,
        "manifest_proofs": bundle["manifest_proofs"],
    }


def verify_readback(conn) -> dict[str, Any]:
    annual_obs = int(conn.execute(text("""
        SELECT count(*) FROM fact_observation
        WHERE domain='hydrology' AND canonical_metadata->>'source_name'=:s
    """), {"s": SRC_ANNUAL_NAME}).scalar_one())
    persona_clim_obs = int(conn.execute(text("""
        SELECT count(*) FROM fact_observation
        WHERE domain='meteorology_climatology' AND canonical_metadata->>'source_name'=:s
    """), {"s": SRC_PERSONA_NAME}).scalar_one())
    legacy_clim_obs = int(conn.execute(text("""
        SELECT count(*) FROM fact_observation
        WHERE domain='meteorology_climatology' AND canonical_metadata->>'source'='kazhydromet-climate-reference-statistics'
    """)).scalar_one())
    persona_period_obs = int(conn.execute(text("""
        SELECT count(*) FROM fact_observation
        WHERE domain='meteorology_period_statistics' AND canonical_metadata->>'source_name'=:s
    """), {"s": SRC_PERSONA_NAME}).scalar_one())
    without_prov = int(conn.execute(text("""
        SELECT count(*) FROM fact_observation f
        WHERE f.canonical_metadata->>'source_name' IN (:s1, :s2)
          AND NOT EXISTS (SELECT 1 FROM fact_provenance p WHERE p.canonical_fact_id = f.canonical_fact_id)
    """), {"s1": SRC_ANNUAL_NAME, "s2": SRC_PERSONA_NAME}).scalar_one())
    unit_inconsistencies = int(conn.execute(text("""
        SELECT count(*) FROM (
            SELECT parameter_id FROM fact_observation WHERE unit IS NOT NULL GROUP BY parameter_id HAVING count(DISTINCT unit) > 1
        ) u
    """)).scalar_one())
    hpp_overlap_groups = int(conn.execute(text("""
        SELECT count(*) FROM vw_hpp_hydrology_source_overlap v
        WHERE EXISTS (
            SELECT 1 FROM fact_observation f
            WHERE f.entity_id = v.station_entity_id
              AND f.parameter_id = v.parameter_id
              AND f.observation_date = v.observation_date
              AND f.canonical_metadata->>'source_name' IN (:s1, :s2)
        )
    """), {"s1": SRC_ANNUAL_NAME, "s2": SRC_PERSONA_NAME}).scalar_one())

    table_counts = {}
    for tbl in [
        "fact_archive_cleaning_catalog",
        "fact_source_qualification_ledger",
        "fact_annual_source_symbol_annotation",
        "fact_cross_archive_conflict_ledger",
        "fact_provider_request_outcome",
        "fact_annual_water_temperature_staged",
        "fact_annual_measured_discharge_spot",
        "fact_annual_ice_snow_staged",
        "fact_annual_lake_level_staged",
        "fact_annual_hydrological_event_staged",
        "fact_climate_decadal_inventory",
        "fact_climate_subdaily_inventory",
    ]:
        table_counts[tbl] = int(conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one())
        if table_counts[tbl] != EXPECTED_COUNTS[tbl]:
            raise ValueError(f"Readback count mismatch on {tbl}: {table_counts[tbl]} != {EXPECTED_COUNTS[tbl]}")

    if annual_obs != EXPECTED_COUNTS["annual_source_only_numeric_observations"]:
        raise ValueError(f"Annual observation readback mismatch: {annual_obs}")
    if persona_clim_obs != EXPECTED_COUNTS["persona_new_climatology_observations"]:
        raise ValueError(f"Persona climatology observation readback mismatch: {persona_clim_obs}")
    if legacy_clim_obs != 1049:
        raise ValueError(f"Legacy climatology count changed: {legacy_clim_obs}")
    if persona_period_obs != EXPECTED_COUNTS["persona_period_statistics_observations"]:
        raise ValueError(f"Persona period statistics readback mismatch: {persona_period_obs}")
    if without_prov != 0:
        raise ValueError(f"Found {without_prov} observations without provenance")
    if unit_inconsistencies != 0:
        raise ValueError(f"Found {unit_inconsistencies} unit inconsistency parameter groups")
    if hpp_overlap_groups != 0:
        raise ValueError(f"Found {hpp_overlap_groups} ambiguous daily HPP source overlap groups")

    total_facts = int(conn.execute(text("SELECT count(*) FROM fact_observation")).scalar_one())
    return {
        "status": "EXACT_READBACK_VERIFIED",
        "fact_observation_total": total_facts,
        "annual_source_only_numeric_observations": annual_obs,
        "persona_new_climatology_observations": persona_clim_obs,
        "legacy_climatology_observations_preserved": legacy_clim_obs,
        "persona_period_statistics_observations": persona_period_obs,
        "without_provenance": without_prov,
        "unit_inconsistency_parameter_groups": unit_inconsistencies,
        "hpp_source_overlap_groups": hpp_overlap_groups,
        "staged_table_counts": table_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--check-db", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--database-url-env", default="DWH_DATABASE_URL")
    parser.add_argument("--db-host")
    parser.add_argument("--db-port", type=int)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()

    if sum(bool(x) for x in (args.apply, args.check_db, args.verify_only)) > 1:
        raise ValueError("Choose at most one of --apply, --check-db, --verify-only")

    if not (args.apply or args.check_db or args.verify_only):
        bundle = prepare_bundle()
        summary = {
            "mode": "OFFLINE_DRY_RUN_VERIFIED",
            "applied": False,
            "scope_id": SCOPE_ID,
            "boundary_sha256": BOUNDARY_SHA256,
            "counts": bundle["counts"],
            "manifest_proofs": bundle["manifest_proofs"],
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(summary))
        return

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    url = make_url(os.environ[args.database_url_env])
    if args.db_host:
        url = url.set(host=args.db_host)
    if args.db_port:
        url = url.set(port=args.db_port)
    eng = create_engine(url)
    try:
        if args.verify_only:
            with eng.connect() as conn:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                readback = verify_readback(conn)
            summary = {
                "mode": "READ_ONLY_VERIFIED",
                "applied": False,
                "scope_id": SCOPE_ID,
                "boundary_sha256": BOUNDARY_SHA256,
                "readback": readback,
            }
        elif args.check_db:
            with eng.connect() as conn:
                tx = conn.begin()
                try:
                    before_total = int(conn.execute(text("SELECT count(*) FROM fact_observation")).scalar_one())
                    first_pass = ingest_into_db(conn)
                    readback = verify_readback(conn)
                    tx.rollback()
                except Exception:
                    tx.rollback()
                    raise
            summary = {
                "mode": "ROLLED_BACK_DB_TRIAL_VERIFIED",
                "applied": False,
                "scope_id": SCOPE_ID,
                "boundary_sha256": BOUNDARY_SHA256,
                "fact_observation_before": before_total,
                "first_pass": first_pass,
                "readback_before_rollback": readback,
            }
        else:
            with eng.connect() as conn:
                tx = conn.begin()
                try:
                    before_total = int(conn.execute(text("SELECT count(*) FROM fact_observation")).scalar_one())
                    first_pass = ingest_into_db(conn)
                    tx.commit()
                except Exception:
                    tx.rollback()
                    raise
            # Immediate idempotency replay check + read-only verification
            with eng.connect() as conn:
                tx = conn.begin()
                try:
                    replay_pass = ingest_into_db(conn)
                    tx.commit()
                except Exception:
                    tx.rollback()
                    raise
            if replay_pass["inserted_observations"] != 0 or any(v != 0 for v in replay_pass["staged_table_inserts"].values()):
                raise ValueError(f"Idempotency replay inserted non-zero rows: {replay_pass}")
            with eng.connect() as conn:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                readback = verify_readback(conn)
            summary = {
                "mode": "APPLIED_AND_REPLAY_VERIFIED",
                "applied": True,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "scope_id": SCOPE_ID,
                "boundary_sha256": BOUNDARY_SHA256,
                "fact_observation_before": before_total,
                "fact_observation_after": readback["fact_observation_total"],
                "first_pass": first_pass,
                "replay_pass": replay_pass,
                "readback": readback,
            }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(summary))
    finally:
        eng.dispose()


if __name__ == "__main__":
    main()
