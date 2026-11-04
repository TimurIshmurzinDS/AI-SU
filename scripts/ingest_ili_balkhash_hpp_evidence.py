"""Validate and add curated pilot facts without altering original DWH facts.

Default is a read-only dry run. --apply creates two additive tables and upserts
this evidence transactionally. Raw files are mandatory and checksum verified.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
from urllib.parse import urlparse

from sqlalchemy import bindparam, inspect, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

METRICS = {
    "installed_capacity_mw": "MW", "design_head_m": "m", "design_discharge_m3_s": "m3/s",
    "design_mean_annual_energy_mwh": "MWh", "reservoir_total_storage_m3": "m3",
    "reservoir_active_storage_m3": "m3", "generation_annual_mwh": "MWh",
    "reported_net_income_kzt": "KZT", "reported_employee_count": "persons",
    "dam_height_m": "m", "regulatory_minimum_release_m3_s": "m3/s",
}
BASES = {"DESIGN_PARAMETER", "REPORTED_SPECIFICATION", "OBSERVED_REPORT", "REPORTING_YEAR_SNAPSHOT", "DATED_SOURCE_REPORT"}
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS pilot_evidence_source (
        source_id TEXT PRIMARY KEY, url TEXT NOT NULL, retrieved_at TEXT NOT NULL,
        sha256 TEXT NOT NULL, local_path TEXT NOT NULL, publisher TEXT,
        document_title TEXT, metadata_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS fact_pilot_evidence (
        evidence_id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES pilot_evidence_source(source_id),
        entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id), metric TEXT NOT NULL,
        value_numeric DOUBLE PRECISION, value_text TEXT, unit TEXT,
        period_start TEXT, period_end TEXT, reporting_year INTEGER,
        temporal_basis TEXT NOT NULL, source_locator TEXT NOT NULL, metadata_json TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_pilot_evidence_entity_metric ON fact_pilot_evidence(entity_id, metric)",
]


def fetch_missing_sources(payload, *, root=ROOT, max_bytes=20 * 1024 * 1024):
    """Explicitly restore absent public archives; never replace existing bytes.

    Validate every destination before network access. Publish only after the
    streamed bytes match the declared checksum, using an atomic no-clobber link.
    """
    root = Path(root).resolve()
    pending = []
    for source in payload['sources']:
        relative = source['local_path']
        path = (root / relative).resolve()
        if Path(relative).is_absolute() or '..' in Path(relative).parts or not path.is_relative_to(root):
            raise ValueError('Source archive path must stay within evidence root')
        url = urlparse(source['url'])
        if url.scheme not in {'http', 'https'} or not url.netloc or url.username or url.password:
            raise ValueError('Public HTTP(S) source URL required')
        if not re.fullmatch(r'[0-9a-f]{64}', source['sha256']):
            raise ValueError('Invalid source checksum')
        if not path.exists():
            pending.append((path, source))
    fetched = 0
    for path, source in pending:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with urllib.request.urlopen(source['url'], timeout=30) as response:
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.download-', delete=False) as output:
                    temporary = Path(output.name)
                    digest, total = hashlib.sha256(), 0
                    while chunk := response.read(64 * 1024):
                        total += len(chunk)
                        if total > max_bytes:
                            raise ValueError('Source exceeds download size limit')
                        digest.update(chunk)
                        output.write(chunk)
            if digest.hexdigest() != source['sha256']:
                raise ValueError('Downloaded source checksum mismatch; source has changed')
            try:
                os.link(temporary, path)
                fetched += 1
            except FileExistsError:
                # Another writer won the race: leave its bytes untouched.
                if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
                    raise ValueError('Existing source checksum mismatch')
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return fetched


def _nonempty(item, field):
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _date(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Period dates must use YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Period dates must use YYYY-MM-DD")
    return parsed


def ingest_pilot_evidence(payload: dict, db, *, root: Path = ROOT, apply: bool = False) -> dict:
    if payload.get("schema_version") != "ili-balkhash-hpp-evidence/v1":
        raise ValueError("Unsupported pilot evidence schema")
    sources, facts = payload.get("sources"), payload.get("facts")
    if not isinstance(sources, list) or not isinstance(facts, list) or not sources or not facts:
        raise ValueError("Sources and facts must be nonempty lists")
    if len(sources) > 100 or len(facts) > 10000:
        raise ValueError("Pilot payload exceeds bounded limits")
    source_ids, evidence_ids = set(), set()
    source_rows, fact_rows = [], []
    root = root.resolve()
    for source in sources:
        source_id = _nonempty(source, "source_id")
        if source_id in source_ids:
            raise ValueError("Duplicate source_id")
        source_ids.add(source_id)
        url = _nonempty(source, "url")
        if urlparse(url).scheme not in {"https", "http"} or not urlparse(url).netloc:
            raise ValueError("Public HTTP(S) source URL required")
        retrieved = datetime.fromisoformat(_nonempty(source, "retrieved_at"))
        if retrieved.tzinfo is None:
            raise ValueError("retrieved_at must include timezone")
        digest = _nonempty(source, "sha256")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid source checksum")
        relative = _nonempty(source, "local_path")
        if Path(relative).is_absolute():
            raise ValueError("Source archive path must be relative")
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Source archive must exist within evidence root")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Source archive checksum mismatch")
        source_rows.append({key: source.get(key) for key in ("source_id", "url", "retrieved_at", "sha256", "local_path", "publisher", "document_title")}
                           | {"metadata_json": json.dumps(source.get("metadata", {}), ensure_ascii=False, sort_keys=True, allow_nan=False)})
    for fact in facts:
        evidence_id = _nonempty(fact, "evidence_id")
        if evidence_id in evidence_ids:
            raise ValueError("Duplicate evidence_id")
        evidence_ids.add(evidence_id)
        if fact.get("source_id") not in source_ids:
            raise ValueError("Unknown source reference")
        _nonempty(fact, "entity_id")
        _nonempty(fact, "source_locator")
        metric = fact.get("metric")
        if metric not in METRICS or fact.get("unit") != METRICS[metric]:
            raise ValueError("Metric and unit do not match the curated pilot contract")
        value = fact.get("value_numeric")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Pilot numeric value must be finite")
        if metric != "reported_net_income_kzt" and value < 0:
            raise ValueError("Pilot physical values cannot be negative")
        if metric == "reported_employee_count" and value != int(value):
            raise ValueError("Employee count must be an integer")
        basis = fact.get("temporal_basis")
        if basis not in BASES:
            raise ValueError("Unsupported temporal basis")
        if metric.startswith("design_") and basis != "DESIGN_PARAMETER":
            raise ValueError("Design parameters cannot be published as observations")
        start, end = _date(fact.get("period_start")), _date(fact.get("period_end"))
        if (start is None) != (end is None) or (start and start > end):
            raise ValueError("Period must have both ordered dates or neither")
        if basis == "OBSERVED_REPORT" and not (start and end):
            raise ValueError("Observed reports require explicit periods")
        year = fact.get("reporting_year")
        if year is not None and (isinstance(year, bool) or not isinstance(year, int) or not 1900 <= year <= 2200):
            raise ValueError("Invalid reporting year")
        if year is not None and start and (start.year != year or end.year != year):
            raise ValueError("Period does not match reporting year")
        fact_rows.append({key: fact.get(key) for key in ("evidence_id", "source_id", "entity_id", "metric", "value_numeric", "value_text", "unit", "period_start", "period_end", "reporting_year", "temporal_basis", "source_locator")}
                         | {"metadata_json": json.dumps(fact.get("metadata", {}), ensure_ascii=False, sort_keys=True, allow_nan=False)})
    entity_ids = {row["entity_id"] for row in fact_rows}
    with db.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SET LOCAL statement_timeout='12000ms'"))
            if not apply:
                connection.execute(text("SET TRANSACTION READ ONLY"))
        known = set(connection.execute(text("SELECT entity_id FROM dim_entity WHERE entity_id IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": sorted(entity_ids)}).scalars())
        if known != entity_ids:
            raise ValueError("Unknown canonical entity IDs: " + ", ".join(sorted(entity_ids-known)))
        if inspect(connection).has_table("pilot_evidence_source"):
            existing = dict(connection.execute(text("SELECT source_id,sha256 FROM pilot_evidence_source WHERE source_id IN :ids").bindparams(bindparam("ids", expanding=True)), {"ids": sorted(source_ids)}).all())
            if any(row["source_id"] in existing and existing[row["source_id"]] != row["sha256"] for row in source_rows):
                raise ValueError("Existing source checksum cannot change; use a versioned source ID")
        if apply:
            for statement in SCHEMA:
                connection.execute(text(statement))
            for table, rows, key in (("pilot_evidence_source", source_rows, "source_id"), ("fact_pilot_evidence", fact_rows, "evidence_id")):
                columns = list(rows[0])
                statement = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join(':'+name for name in columns)}) ON CONFLICT ({key}) DO UPDATE SET " + ",".join(f"{name}=excluded.{name}" for name in columns if name != key)
                connection.execute(text(statement), rows)
    return {"mode": "APPLIED" if apply else "DRY_RUN", "source_count": len(source_rows),
            "fact_count": len(fact_rows), "entity_count": len(entity_ids),
            "source_checksums_verified": True, "original_fact_tables_modified": False,
            "temporal_bases": sorted({row["temporal_basis"] for row in fact_rows})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/assessment_context/ili_balkhash_hpp_sources.json")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--fetch-missing", action="store_true",
                        help="Download absent public archives only; require exact declared SHA-256 (20 MiB limit)")
    arguments = parser.parse_args()
    payload = json.loads(arguments.source.read_text(encoding="utf-8"))
    if arguments.fetch_missing:
        fetch_missing_sources(payload)
    from backend.analytics.service import engine
    db = engine()
    try:
        result = ingest_pilot_evidence(payload, db, apply=arguments.apply)
        print(json.dumps(result, indent=2))
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
