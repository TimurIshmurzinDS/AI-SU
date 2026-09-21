"""Bounded ingestion of one public data.egov.kz water-use dataset via the parser."""
from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlencode

from sqlalchemy import create_engine, text as sql_text

from src.core.config import settings
from src.core.enums import SourceOrigin
from src.dwh.config import DWHConfig
from src.ingestion.checksum import calculate_sha256
from src.ingestion.service import IngestionService
from src.sources.automatic.downloader import HTTPDownloader
from src.storage.catalog import AssetCatalog


DATASET_ID = "su_zhinaudyn_negizgi_korsetkis"
VERSION = "v1"
BASE = "https://data.egov.kz"
VIEW_URL = f"{BASE}/datasets/view?index={DATASET_ID}"
META_URL = f"{BASE}/meta/{DATASET_ID}/{VERSION}"
PROFILE = "data-egov-water"
METRICS = {"waterintakeru": "water_withdrawal_reported",
           "wateruseru": "water_use_reported",
           "drainageru": "water_drainage_reported"}
MAX_ROWS = 100


def _page_url(page: int) -> str:
    return BASE + "/datasets/getdata?" + urlencode({
        "index": DATASET_ID, "version": VERSION, "page": page, "count": 20,
        "text": "", "column": "", "order": "",
    })


def _ingest_json(url: str, *, resource_kind: str) -> tuple[str, dict]:
    download = HTTPDownloader(timeout=30, request_headers={
        "X-Requested-With": "XMLHttpRequest", "Referer": VIEW_URL,
    }).download(url)
    if download.content_type != "application/json" or download.size_bytes > 500_000:
        raise ValueError("DATA_EGOV_UNEXPECTED_RESPONSE")
    payload = json.loads(download.local_path.read_text(encoding="utf-8"))
    digest = calculate_sha256(download.local_path)
    existing = next(
        (
            asset
            for asset in AssetCatalog().find_by_source("data_egov_water")
            if asset.sha256 == digest and asset.source_url == download.final_url
        ),
        None,
    )
    if existing is not None:
        extracted = settings.extracted_dir / existing.asset_id / "document.json"
        if extracted.is_file():
            return existing.asset_id, payload
    result = IngestionService().ingest_and_parse(
        download.local_path, source_origin=SourceOrigin.AUTO_DOWNLOAD,
        source_name="data_egov_water", source_url=download.final_url,
        extra_metadata={"source_page_url": VIEW_URL,
                        "resource_label": f"{DATASET_ID}/{VERSION} {resource_kind}",
                        "discovery_metadata": {"source_profile": PROFILE,
                                               "resource_kind": resource_kind,
                                               "dataset_id": DATASET_ID, "version": VERSION},
                        "download_content_type": download.content_type},
    )
    if not result["validation"].valid:
        raise ValueError("DATA_EGOV_JSON_PARSE_FAILED")
    return result["asset"].asset_id, payload


def harvest_dataset() -> dict:
    """Save source metadata and at most five AJAX pages as Raw parser assets."""
    meta_asset, meta = _ingest_json(META_URL, resource_kind="dataset_metadata")
    if (meta.get("apiUri") != DATASET_ID or not isinstance(meta.get("fields"), dict)
            or not set(METRICS).issubset(meta["fields"])):
        raise ValueError("DATA_EGOV_SCHEMA_CHANGED")
    page_assets: list[str] = []
    total: int | None = None
    for page in range(1, 6):
        asset_id, payload = _ingest_json(_page_url(page), resource_kind="dataset_rows")
        count = int(payload.get("totalCount", -1))
        elements = payload.get("elements")
        if (not isinstance(elements, list) or count < 1 or count > MAX_ROWS
                or (total is not None and total != count)):
            raise ValueError("DATA_EGOV_ROW_COUNT_CHANGED")
        total = count
        page_assets.append(asset_id)
        if len(page_assets) * 20 >= total:
            break
    if total is None or len(page_assets) * 20 < total:
        raise ValueError("DATA_EGOV_INCOMPLETE_PAGINATION")
    return {"dataset_id": DATASET_ID, "version": VERSION,
            "metadata_asset_id": meta_asset, "row_asset_ids": page_assets,
            "expected_rows": total}


def _verified_raw(asset_id: str) -> tuple[dict, str]:
    asset = AssetCatalog().find_asset(asset_id)
    if not asset or not asset.sha256 or not asset.stored_path:
        raise ValueError("REGISTERED_DATA_EGOV_ASSET_REQUIRED")
    raw = Path(asset.stored_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != asset.sha256:
        raise ValueError("SOURCE_ASSET_CHECKSUM_MISMATCH")
    extracted = settings.extracted_dir / asset_id / "document.json"
    if json.loads(extracted.read_text(encoding="utf-8")).get("asset_id") != asset_id:
        raise ValueError("EXTRACTED_ASSET_MISMATCH")
    return json.loads(raw), asset.sha256


def _number(value: object) -> str:
    if not isinstance(value, (str, int, float)) or not re.fullmatch(
            r"-?\d+(?:\.\d+)?", str(value).strip()):
        raise ValueError("DATA_EGOV_NON_NUMERIC_METRIC")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValueError("DATA_EGOV_NON_NUMERIC_METRIC") from exc
    if not number.is_finite():
        raise ValueError("DATA_EGOV_NON_FINITE_METRIC")
    return str(number)


def normalize_dataset(manifest: dict, *, output_root: Path | None = None) -> dict:
    meta, meta_sha = _verified_raw(manifest["metadata_asset_id"])
    if meta.get("apiUri") != DATASET_ID or not set(METRICS).issubset(meta.get("fields") or {}):
        raise ValueError("DATA_EGOV_SCHEMA_CHANGED")
    records = []
    seen = set()
    for asset_id in manifest["row_asset_ids"]:
        page, source_sha = _verified_raw(asset_id)
        for row_index, row in enumerate(page.get("elements") or []):
            row_id = str(row.get("id") or "").strip()
            category = str(row.get("typeofuseru") or "").strip()
            if not row_id.isdigit() or not category or row_id in seen:
                raise ValueError("DATA_EGOV_ROW_IDENTITY_INVALID")
            seen.add(row_id)
            records.append({
                "row_id": row_id, "category_ru": category,
                "values": {name: _number(row[field]) for field, name in METRICS.items()},
                "unit": None, "observation_date": None,
                "unit_status": "UNSPECIFIED_BY_SOURCE",
                "period_status": "UNSPECIFIED_BY_SOURCE",
                "dataset_id": DATASET_ID, "dataset_version": VERSION,
                "source_asset_id": asset_id, "source_sha256": source_sha,
                "source_url": _page_url((manifest["row_asset_ids"].index(asset_id) + 1)),
                "source_json_path": f"/elements/{row_index}",
                "record_id": "egov-water-" + hashlib.sha256(
                    f"{DATASET_ID}|{VERSION}|{row_id}".encode()).hexdigest()[:24],
            })
    if len(records) != int(manifest["expected_rows"]):
        raise ValueError("DATA_EGOV_INCOMPLETE_PAGINATION")
    root = output_root or settings.bronze_dir / "normalized" / "data_egov_water"
    root.mkdir(parents=True, exist_ok=True)
    output = root / f"{DATASET_ID}_{VERSION}.json"
    payload = {"source_profile": PROFILE, "dataset_id": DATASET_ID,
               "version": VERSION, "metadata_asset_id": manifest["metadata_asset_id"],
               "metadata_sha256": meta_sha, "record_count": len(records),
               "metric_count": len(records) * len(METRICS), "records": records,
               "scope": "Republic of Kazakhstan; water-use categories",
               "unit_status": "UNSPECIFIED_BY_SOURCE",
               "period_status": "UNSPECIFIED_BY_SOURCE"}
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"path": str(output), "record_count": len(records),
            "metric_count": payload["metric_count"]}


def load_dataset_to_dwh(*, normalized_path: Path | None = None) -> dict:
    """Store source values with null unit/date; never treat them as 2026 volumes."""
    path = normalized_path or (settings.bronze_dir / "normalized" / "data_egov_water" /
                               f"{DATASET_ID}_{VERSION}.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload.get("records") or []
    if (payload.get("source_profile") != PROFILE or payload.get("dataset_id") != DATASET_ID
            or payload.get("version") != VERSION or not 1 <= len(records) <= MAX_ROWS
            or payload.get("record_count") != len(records)
            or payload.get("metric_count") != len(records) * len(METRICS)
            or len({record.get("row_id") for record in records}) != len(records)):
        raise ValueError("DATA_EGOV_NORMALIZED_DATASET_INVALID")
    meta, meta_sha = _verified_raw(payload["metadata_asset_id"])
    if (meta_sha != payload["metadata_sha256"] or meta.get("apiUri") != DATASET_ID
            or not set(METRICS).issubset(meta.get("fields") or {})):
        raise ValueError("DATA_EGOV_METADATA_SOURCE_CHANGED")
    assets = {record["source_asset_id"]: AssetCatalog().find_asset(record["source_asset_id"])
              for record in records}
    for record in records:
        asset = assets[record["source_asset_id"]]
        if (asset.sha256 != record["source_sha256"] or record.get("unit") is not None
                or record.get("observation_date") is not None
                or set(record.get("values") or {}) != set(METRICS.values())):
            raise ValueError("DATA_EGOV_ROW_PROVENANCE_INVALID")
    database_url = DWHConfig.from_env().database_url.replace(
        "postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(database_url, pool_pre_ping=True)
    inserted = 0
    try:
        with engine.begin() as conn:
            conn.execute(sql_text(
                "INSERT INTO dim_source(source_id,source_name,source_type,base_url,metadata) "
                "VALUES ('src_data_egov_water','data.egov.kz','public_dataset','https://data.egov.kz',"
                "CAST(:metadata AS jsonb)) ON CONFLICT (source_id) DO NOTHING"),
                {"metadata": json.dumps({"source_profile": PROFILE,
                                         "dataset_id": DATASET_ID, "version": VERSION})})
            for asset_id in [payload["metadata_asset_id"], *assets]:
                asset = (AssetCatalog().find_asset(asset_id) if asset_id == payload["metadata_asset_id"]
                         else assets[asset_id])
                conn.execute(sql_text(
                    "INSERT INTO dim_document(asset_id,source_id,original_filename,source_url,"
                    "detected_format,detected_mime_type,sha256,bronze_path,retrieved_at,metadata) "
                    "VALUES (:id,'src_data_egov_water',:filename,:url,:format,:mime,:sha,:path,"
                    ":retrieved,CAST(:metadata AS jsonb)) ON CONFLICT (asset_id) DO NOTHING"),
                    {"id": asset_id, "filename": asset.original_filename,
                     "url": asset.source_url, "format": asset.detected_format.value,
                     "mime": asset.detected_mime, "sha": asset.sha256,
                     "path": asset.stored_path, "retrieved": asset.retrieved_at,
                     "metadata": json.dumps({"source_profile": PROFILE,
                                             "dataset_id": DATASET_ID, "version": VERSION,
                                             "resource_kind": "dataset_metadata" if asset_id == payload["metadata_asset_id"] else "dataset_rows"})})
            for metric in METRICS.values():
                parameter_id = "param_" + hashlib.sha256(f"WaterUse|{metric}".encode()).hexdigest()[:32]
                conn.execute(sql_text(
                    "INSERT INTO dim_parameter(parameter_id,domain,parameter_name,canonical_unit,"
                    "value_type,metadata) VALUES (:id,'WaterUse',:name,NULL,'numeric',"
                    "CAST(:metadata AS jsonb)) ON CONFLICT (domain,parameter_name) DO NOTHING"),
                    {"id": parameter_id, "name": metric,
                     "metadata": json.dumps({"unit_status": "UNSPECIFIED_BY_SOURCE",
                                             "period_status": "UNSPECIFIED_BY_SOURCE",
                                             "dataset_id": DATASET_ID})})
            for record in records:
                entity_id = "ent_" + hashlib.sha256(
                    f"data.egov.kz|{DATASET_ID}|{VERSION}|category|{record['row_id']}".encode()).hexdigest()[:32]
                entity_name = record["category_ru"]
                conn.execute(sql_text(
                    "INSERT INTO dim_entity(entity_id,entity_type,canonical_name,normalized_name,"
                    "metadata) VALUES (:id,'WaterUseCategory',:name,:normalized,CAST(:metadata AS jsonb)) "
                    "ON CONFLICT (entity_id) DO NOTHING"),
                    {"id": entity_id, "name": entity_name,
                     "normalized": entity_name.casefold(),
                     "metadata": json.dumps({"source_profile": PROFILE,
                                             "dataset_id": DATASET_ID,
                                             "dataset_row_id": record["row_id"],
                                             "geographic_scope": "Republic of Kazakhstan",
                                             "aggregate_category": "всего" in entity_name.casefold()},
                                            ensure_ascii=False)})
                for metric, value in record["values"].items():
                    parameter_id = "param_" + hashlib.sha256(f"WaterUse|{metric}".encode()).hexdigest()[:32]
                    fact_id = "fact_" + hashlib.sha256(
                        f"{DATASET_ID}|{VERSION}|{record['row_id']}|{metric}".encode()).hexdigest()[:32]
                    existing = conn.execute(sql_text(
                        "SELECT value_numeric,unit,observation_date,entity_id "
                        "FROM fact_observation WHERE canonical_fact_id=:id"),
                        {"id": fact_id}).mappings().one_or_none()
                    if existing and (float(existing["value_numeric"]) != float(Decimal(value))
                                     or existing["unit"] is not None
                                     or existing["observation_date"] is not None
                                     or existing["entity_id"] != entity_id):
                        raise ValueError("DATA_EGOV_FACT_ID_COLLISION")
                    result = conn.execute(sql_text(
                        "INSERT INTO fact_observation(canonical_fact_id,entity_id,parameter_id,"
                        "observation_date,value_numeric,unit,domain,canonical_metadata) "
                        "VALUES (:fact,:entity,:parameter,NULL,:value,NULL,'WaterUse',"
                        "CAST(:metadata AS jsonb)) ON CONFLICT (canonical_fact_id) DO NOTHING "
                        "RETURNING canonical_fact_id"),
                        {"fact": fact_id, "entity": entity_id, "parameter": parameter_id,
                         "value": float(Decimal(value)),
                         "metadata": json.dumps({"source_profile": PROFILE,
                                                 "dataset_id": DATASET_ID,
                                                 "dataset_version": VERSION,
                                                 "dataset_row_id": record["row_id"],
                                                 "source_value_text": value,
                                                 "unit_status": "UNSPECIFIED_BY_SOURCE",
                                                 "period_status": "UNSPECIFIED_BY_SOURCE",
                                                 "geographic_scope": "Republic of Kazakhstan",
                                                 "source_json_path": record["source_json_path"] + "/" +
                                                 next(k for k, v in METRICS.items() if v == metric)},
                                                ensure_ascii=False)})
                    inserted += int(result.scalar_one_or_none() is not None)
                    conn.execute(sql_text(
                        "INSERT INTO fact_provenance(canonical_fact_id,asset_id,source_id,evidence_id,"
                        "validation_score,metadata) VALUES (:fact,:asset,'src_data_egov_water',"
                        ":evidence,1.0,CAST(:metadata AS jsonb)) "
                        "ON CONFLICT (canonical_fact_id,asset_id,evidence_id) DO NOTHING"),
                        {"fact": fact_id, "asset": record["source_asset_id"],
                         "evidence": f"{record['record_id']}:{metric}",
                         "metadata": json.dumps({"source_url": record["source_url"],
                                                 "source_sha256": record["source_sha256"],
                                                 "source_json_path": record["source_json_path"],
                                                 "unit_status": "UNSPECIFIED_BY_SOURCE",
                                                 "period_status": "UNSPECIFIED_BY_SOURCE"})})
    finally:
        engine.dispose()
    return {"dataset_id": DATASET_ID, "category_rows": len(records),
            "canonical_facts": len(records) * len(METRICS), "facts_added": inserted,
            "unit_status": "UNSPECIFIED_BY_SOURCE",
            "period_status": "UNSPECIFIED_BY_SOURCE"}
