from __future__ import annotations

import csv
import hashlib
import json
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from openpyxl import load_workbook

from src.canonical.entity_registry import EntityRegistry
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.loader import DWHLoader
from src.ingestion.checksum import calculate_sha256


RECORD_NAMESPACE = uuid.UUID("bf2da415-aeec-4ea7-908c-c56b1363c8f1")
TABULAR_SUFFIXES = {".csv", ".xls", ".xlsx"}
RESTRICTED_FILES = {"Выгрузка-02.2026.xlsx"}
RESTRICTED_SHEETS = {
    "Сводная (БИН, местоположение) (1) (1).xlsx": {"ЭПО"},
}
RESTRICTED_COLUMN_TOKENS = ("фио", "телефон", "email", "e-mail", "контакты")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fact_source_tabular_record (
    record_id TEXT PRIMARY KEY,
    asset_id TEXT NOT NULL REFERENCES dim_document(asset_id),
    source_sha256 TEXT NOT NULL,
    source_file TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    source_row INTEGER NOT NULL,
    record JSONB NOT NULL,
    numeric_values JSONB NOT NULL DEFAULT '{}'::jsonb,
    temporal_values JSONB NOT NULL DEFAULT '{}'::jsonb,
    basin_entity_id TEXT,
    basin_evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(source_sha256, sheet_name, source_row)
);
CREATE INDEX IF NOT EXISTS idx_source_tabular_asset ON fact_source_tabular_record(asset_id);
CREATE INDEX IF NOT EXISTS idx_source_tabular_basin ON fact_source_tabular_record(basin_entity_id)
    WHERE basin_entity_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS source_tabular_import (
    source_sha256 TEXT NOT NULL,
    source_file TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    asset_id TEXT NOT NULL REFERENCES dim_document(asset_id),
    row_count INTEGER NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(source_sha256, sheet_name)
);
CREATE OR REPLACE VIEW vw_source_tabular_inventory AS
SELECT source_file, sheet_name, source_sha256, COUNT(*) AS rows,
       COUNT(*) FILTER (WHERE basin_entity_id IS NOT NULL) AS ile_balkhash_rows
FROM fact_source_tabular_record
GROUP BY source_file, sheet_name, source_sha256;
CREATE OR REPLACE VIEW vw_ile_balkhash_source_records AS
SELECT * FROM fact_source_tabular_record WHERE basin_entity_id IS NOT NULL;
"""


def _value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _headers(values: tuple[Any, ...]) -> list[str]:
    used: dict[str, int] = {}
    result = []
    for index, value in enumerate(values):
        base = str(value).strip() if value not in (None, "") else f"column_{index + 1}"
        count = used.get(base, 0) + 1
        used[base] = count
        result.append(base if count == 1 else f"{base}_{count}")
    return result


def _excel_rows(path: Path) -> Iterator[tuple[str, int, dict[str, Any]]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            header = None
            for row_number, values in enumerate(rows, start=1):
                if not any(value not in (None, "") for value in values):
                    continue
                if header is None:
                    header = _headers(values)
                    continue
                record = {
                    header[index]: _value(value)
                    for index, value in enumerate(values[: len(header)])
                    if value not in (None, "")
                }
                if record:
                    yield sheet.title, row_number, record
    finally:
        workbook.close()


def _csv_rows(path: Path) -> Iterator[tuple[str, int, dict[str, Any]]]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    try:
        delimiter = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    reader = csv.reader(text.splitlines(), delimiter=delimiter)
    try:
        header = _headers(tuple(next(reader)))
    except StopIteration:
        return
    for row_number, values in enumerate(reader, start=2):
        record = {
            header[index]: value
            for index, value in enumerate(values[: len(header)])
            if value != ""
        }
        if record:
            yield "csv", row_number, record


def _rows(path: Path) -> Iterator[tuple[str, int, dict[str, Any]]]:
    if path.suffix.casefold() == ".csv":
        yield from _csv_rows(path)
    else:
        yield from _excel_rows(path)


def _typed_values(record: dict[str, Any]) -> tuple[dict[str, float], dict[str, str]]:
    numeric: dict[str, float] = {}
    temporal: dict[str, str] = {}
    for key, value in record.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            numeric[key] = float(value)
        elif isinstance(value, str) and len(value) >= 10:
            candidate = value[:10]
            try:
                temporal[key] = date.fromisoformat(candidate).isoformat()
            except ValueError:
                pass
    return numeric, temporal


def _basin_gem_index() -> dict[str, str]:
    result = {}
    for entity in EntityRegistry().all():
        if entity.entity_type != "hydropower_plant":
            continue
        gem_id = str((entity.metadata or {}).get("gem_location_id") or "").strip()
        if gem_id:
            result[gem_id] = entity.entity_id
    return result


def _basin_match(record: dict[str, Any], index: dict[str, str]) -> tuple[str | None, dict]:
    for key in ("GEM location ID", "GEM location ID_1"):
        gem_id = str(record.get(key) or "").strip()
        if gem_id and gem_id in index:
            return index[gem_id], {
                "method": "canonical_gem_location_id",
                "source_field": key,
                "source_value": gem_id,
            }
    return None, {}


def sync_source_tabular(
    files_root: str | Path,
    asset_ids: dict[str, str],
    config: DWHConfig | None = None,
) -> dict[str, Any]:
    root = Path(files_root)
    config = config or DWHConfig.from_env()
    loader = DWHLoader(config)
    basin_index = _basin_gem_index()
    stats = {"files": 0, "sheets": 0, "rows": 0, "basin_rows": 0, "skipped_completed": 0}

    for asset_id in sorted(set(asset_ids.values())):
        loader.load_asset(asset_id)

    with connect(config) as conn, conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        conn.commit()

        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.casefold() not in TABULAR_SUFFIXES:
                continue
            if path.name in RESTRICTED_FILES:
                continue
            asset_id = asset_ids.get(path.name)
            if not asset_id:
                continue
            source_sha = calculate_sha256(path)
            stats["files"] += 1

            current_sheet: str | None = None
            current_count = 0
            current_basin = 0
            skip_sheet = False
            batch: list[tuple] = []

            def flush_batch() -> None:
                if not batch:
                    return
                cur.executemany(
                    """
                    INSERT INTO fact_source_tabular_record(
                        record_id, asset_id, source_sha256, source_file, sheet_name,
                        source_row, record, numeric_values, temporal_values,
                        basin_entity_id, basin_evidence
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s::jsonb)
                    ON CONFLICT (record_id) DO UPDATE SET
                        asset_id=EXCLUDED.asset_id, record=EXCLUDED.record,
                        numeric_values=EXCLUDED.numeric_values,
                        temporal_values=EXCLUDED.temporal_values,
                        basin_entity_id=EXCLUDED.basin_entity_id,
                        basin_evidence=EXCLUDED.basin_evidence, updated_at=NOW()
                    """,
                    batch,
                )
                conn.commit()
                batch.clear()

            def finish_sheet() -> None:
                nonlocal current_count, current_basin
                if current_sheet is None:
                    return
                if skip_sheet:
                    stats["skipped_completed"] += current_count
                else:
                    flush_batch()
                    cur.execute(
                        """
                        INSERT INTO source_tabular_import(source_sha256, source_file, sheet_name, asset_id, row_count)
                        VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (source_sha256, sheet_name) DO UPDATE SET
                            source_file=EXCLUDED.source_file, asset_id=EXCLUDED.asset_id,
                            row_count=EXCLUDED.row_count, imported_at=NOW()
                        """,
                        (source_sha, path.name, current_sheet, asset_id, current_count),
                    )
                    conn.commit()
                stats["sheets"] += 1
                stats["rows"] += current_count
                stats["basin_rows"] += current_basin

            for sheet_name, row_number, record in _rows(path):
                if sheet_name.strip() in RESTRICTED_SHEETS.get(path.name, set()):
                    continue
                if path.name in RESTRICTED_SHEETS:
                    record = {
                        key: value
                        for key, value in record.items()
                        if not any(token in key.casefold() for token in RESTRICTED_COLUMN_TOKENS)
                    }
                if sheet_name != current_sheet:
                    finish_sheet()
                    current_sheet = sheet_name
                    current_count = 0
                    current_basin = 0
                    batch.clear()
                    cur.execute(
                        "SELECT row_count FROM source_tabular_import WHERE source_sha256=%s AND sheet_name=%s",
                        (source_sha, sheet_name),
                    )
                    skip_sheet = cur.fetchone() is not None
                current_count += 1
                if skip_sheet:
                    continue
                numeric, temporal = _typed_values(record)
                basin_entity_id, basin_evidence = _basin_match(record, basin_index)
                current_basin += basin_entity_id is not None
                record_id = "srcrow_" + uuid.uuid5(
                    RECORD_NAMESPACE, f"{source_sha}|{sheet_name}|{row_number}"
                ).hex
                batch.append(
                    (
                        record_id, asset_id, source_sha, path.name, sheet_name, row_number,
                        json.dumps(record, ensure_ascii=False, default=str),
                        json.dumps(numeric, ensure_ascii=False),
                        json.dumps(temporal, ensure_ascii=False),
                        basin_entity_id,
                        json.dumps(basin_evidence, ensure_ascii=False),
                    )
                )
                if len(batch) >= 1000:
                    flush_batch()

            finish_sheet()

        cur.execute("SELECT COUNT(*) FROM fact_source_tabular_record")
        stats["dwh_rows_total"] = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM vw_ile_balkhash_source_records")
        stats["dwh_basin_rows_total"] = int(cur.fetchone()[0])
    return stats
