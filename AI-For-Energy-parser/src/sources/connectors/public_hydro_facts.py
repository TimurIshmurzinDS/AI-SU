"""Deterministic, source-quoted Bronze facts from bounded public web pages.

Records remain source assertions. They are not canonical DWH facts until an
entity resolver validates the subject identity and a loader publishes them.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from sqlalchemy import create_engine, text as sql_text

from src.core.config import settings
from src.dwh.config import DWHConfig
from src.storage.catalog import AssetCatalog


PROFILE_PATTERN = {
    "samruk-energy-hydro": "SAMRUK",
    "korem-hydro-auctions": "KOREM",
}
NUMBER = r"(\d+(?:[\s\u00a0]\d{3})*(?:[,.]\d+)?)"
SAMRUK_GROUP = re.compile(rf"Гидроэлектростанциями произведено\s+{NUMBER}\s+млрд\s+кВтч", re.I)
SAMRUK_MOYNAK = re.compile(rf"Мойнакская\s+ГЭС[^.]*?\({NUMBER}\s+млрд\s+кВтч\)", re.I)
KOREM_OFFER = re.compile(
    rf"ТОО\s+[«\"]([^»\"]+)[»\"].*?мощность проекта составляет\s+{NUMBER}\s+МВт,\s*аукционная цена\s*[—–-]\s*{NUMBER}\s+тг/кВт[·*]?ч",
    re.I,
)


def _decimal(value: str) -> float:
    return float(value.replace(" ", "").replace("\u00a0", "").replace(",", "."))


def extract_records(document: dict, profile: str, *, source_asset_id: str,
                    source_sha256: str, source_url: str) -> list[dict]:
    if profile not in PROFILE_PATTERN:
        raise ValueError("UNSUPPORTED_PUBLIC_FACT_PROFILE")
    results: list[dict] = []
    blocks = document.get("text_blocks") or []
    winner_heading = next((index for index, block in enumerate(blocks)
                           if "победителями признаны" in str(block.get("text") or "").casefold()), None)
    for block_index, block in enumerate(blocks):
        text = str(block.get("text") or "")
        facts = []
        if profile == "samruk-energy-hydro":
            match = SAMRUK_GROUP.search(text)
            if match and "2024" in " ".join(b.get("text", "") for b in document["text_blocks"]):
                facts.append({"record_type": "GENERATION", "subject_label": "Samruk-Energy HPP group",
                              "period": "2024", "value": _decimal(match[1]),
                              "unit": "billion_kWh", "normalized_value_kWh": round(_decimal(match[1]) * 1_000_000_000)})
            match = SAMRUK_MOYNAK.search(text)
            if match:
                facts.append({"record_type": "GENERATION", "subject_label": "Мойнакская ГЭС",
                              "period": "2024", "value": _decimal(match[1]),
                              "unit": "billion_kWh", "normalized_value_kWh": round(_decimal(match[1]) * 1_000_000_000)})
        else:
            match = KOREM_OFFER.search(text)
            if match:
                is_award = winner_heading is not None and block_index > winner_heading
                facts.append({"record_type": "HYDRO_AUCTION_AWARD" if is_award else "HYDRO_AUCTION_OFFER",
                              "subject_label": match[1].strip(), "period": "2026-05-22",
                              "capacity_MW": _decimal(match[2]),
                              "auction_price_KZT_per_kWh": _decimal(match[3]),
                              "status": "REPORTED_WINNER" if is_award else "REPORTED_OFFER"})
        for fact in facts:
            fact.update({"source_asset_id": source_asset_id, "source_sha256": source_sha256,
                         "source_url": source_url, "source_profile": profile,
                         "evidence_block_id": block.get("block_id"), "source_excerpt": text,
                         "canonical_entity_id": None, "projection_status": "SOURCE_ASSERTION_ONLY"})
            fact["record_id"] = "public-fact-" + hashlib.sha256(
                f"{source_sha256}|{block.get('block_id')}|{fact['record_type']}|{fact['subject_label']}".encode()
            ).hexdigest()[:24]
            results.append(fact)
    return results


def normalize_asset(asset_id: str, *, output_root: Path | None = None) -> dict:
    asset = AssetCatalog().find_asset(asset_id)
    profile = ((asset.metadata.get("discovery_metadata") or {}).get("source_profile"))
    if profile not in PROFILE_PATTERN or not asset.sha256 or not asset.stored_path:
        raise ValueError("REGISTERED_PUBLIC_SOURCE_ASSET_REQUIRED")
    source = Path(asset.stored_path)
    if hashlib.sha256(source.read_bytes()).hexdigest() != asset.sha256:
        raise ValueError("SOURCE_ASSET_CHECKSUM_MISMATCH")
    extracted = settings.extracted_dir / asset_id / "document.json"
    document = json.loads(extracted.read_text(encoding="utf-8"))
    if document.get("asset_id") != asset_id:
        raise ValueError("EXTRACTED_ASSET_MISMATCH")
    records = extract_records(document, profile, source_asset_id=asset_id,
                              source_sha256=asset.sha256, source_url=asset.source_url or "")
    root = output_root or settings.bronze_dir / "normalized" / "public_hydro_facts"
    root.mkdir(parents=True, exist_ok=True)
    target = root / f"{asset_id}.json"
    payload = {"source_asset_id": asset_id, "source_profile": profile,
               "source_sha256": asset.sha256, "record_count": len(records),
               "records": records, "projection_status": "SOURCE_ASSERTION_ONLY"}
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
    return {"source_asset_id": asset_id, "record_count": len(records), "path": str(target)}


MOYNAK_ENTITY_ID = "ent_7c4a2757383a577a86a6c6ec538a3570"
HYDROPOWER_GENERATION_PARAMETER_ID = "param_35ccfea23d0a5fb1a723fb4d252c8b50"


def load_samruk_moynak_to_dwh(asset_id: str) -> dict:
    """Publish the explicitly reported 2024 Moynak annual fact, idempotently."""
    normalized = settings.bronze_dir / "normalized" / "public_hydro_facts" / f"{asset_id}.json"
    payload = json.loads(normalized.read_text(encoding="utf-8"))
    if payload.get("source_profile") != "samruk-energy-hydro" or payload.get("source_asset_id") != asset_id:
        raise ValueError("SAMRUK_NORMALIZED_ASSET_REQUIRED")
    asset = AssetCatalog().find_asset(asset_id)
    if payload.get("source_sha256") != asset.sha256:
        raise ValueError("SOURCE_ASSET_CHECKSUM_MISMATCH")
    records = [item for item in payload.get("records", [])
               if item.get("subject_label") == "Мойнакская ГЭС"
               and item.get("record_type") == "GENERATION" and item.get("period") == "2024"]
    if len(records) != 1:
        raise ValueError("EXACT_MOYNAK_ANNUAL_FACT_REQUIRED")
    record = records[0]
    if record.get("unit") != "billion_kWh" or not record.get("evidence_block_id"):
        raise ValueError("ANNUAL_FACT_UNIT_OR_EVIDENCE_MISSING")
    fact_id = "fact_" + hashlib.sha256(
        f"{record['record_id']}|{MOYNAK_ENTITY_ID}|2024".encode()
    ).hexdigest()[:32]
    database_url = DWHConfig.from_env().database_url.replace(
        "postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.begin() as conn:
            identity = conn.execute(sql_text(
                "SELECT e.canonical_name, f.facility_type FROM dim_entity e "
                "JOIN dim_energy_facility f ON f.entity_id=e.entity_id "
                "WHERE e.entity_id=:id"), {"id": MOYNAK_ENTITY_ID}).mappings().one_or_none()
            alias_count = conn.execute(sql_text(
                "SELECT COUNT(*) FROM bridge_entity_alias WHERE entity_id=:id AND upper(alias)='MOYNAK'"),
                {"id": MOYNAK_ENTITY_ID}).scalar_one()
            if (not identity or identity["canonical_name"] != "Moynak hydroelectric plant"
                    or identity["facility_type"] != "hydropower_plant" or not alias_count):
                raise ValueError("MOYNAK_CANONICAL_IDENTITY_NOT_VERIFIED")
            parameter = conn.execute(sql_text(
                "SELECT parameter_name, canonical_unit FROM dim_parameter WHERE parameter_id=:id"),
                {"id": HYDROPOWER_GENERATION_PARAMETER_ID}).mappings().one_or_none()
            if not parameter or parameter["parameter_name"] != "hydropower_generation" or parameter["canonical_unit"] != "TWh":
                raise ValueError("HYDROPOWER_PARAMETER_NOT_VERIFIED")
            conn.execute(sql_text(
                "INSERT INTO dim_source(source_id,source_name,source_type,base_url,metadata) "
                "VALUES ('src_samruk_energy','Samruk-Energy','public_web','https://samruk-energy.kz',CAST(:metadata AS jsonb)) "
                "ON CONFLICT (source_id) DO NOTHING"),
                {"metadata": json.dumps({"source_profile": "samruk-energy-hydro"})})
            conn.execute(sql_text(
                "INSERT INTO dim_document(asset_id,source_id,original_filename,source_url,"
                "detected_format,detected_mime_type,sha256,bronze_path,retrieved_at,metadata) "
                "VALUES (:asset_id,'src_samruk_energy',:filename,:url,:format,:mime,:sha,:path,"
                ":retrieved_at,CAST(:metadata AS jsonb)) ON CONFLICT (asset_id) DO NOTHING"),
                {"asset_id": asset_id, "filename": asset.original_filename,
                 "url": asset.source_url, "format": asset.detected_format.value,
                 "mime": asset.detected_mime, "sha": asset.sha256,
                 "path": asset.stored_path, "retrieved_at": asset.retrieved_at,
                 "metadata": json.dumps({"source_profile": "samruk-energy-hydro",
                                         "source_asset_id": asset_id})})
            existing = conn.execute(sql_text(
                "SELECT value_numeric,unit,entity_id FROM fact_observation WHERE canonical_fact_id=:id"),
                {"id": fact_id}).mappings().one_or_none()
            if existing and (float(existing["value_numeric"]) != float(record["value"])
                             or existing["unit"] != "TWh" or existing["entity_id"] != MOYNAK_ENTITY_ID):
                raise ValueError("CANONICAL_FACT_ID_COLLISION")
            metadata = {"source_profile": "samruk-energy-hydro", "source_assertion": True,
                        "source_excerpt": record["source_excerpt"],
                        "source_url": record["source_url"], "source_record_id": record["record_id"],
                        "mapping_method": "reviewed_source_label_and_existing_MOYNAK_alias",
                        "temporal_aggregation": "annual", "period_start": "2024-01-01",
                        "period_end": "2024-12-31", "observation_date_role": "period_end",
                        "original_value": record["value"], "original_unit": "billion_kWh"}
            conn.execute(sql_text(
                "INSERT INTO fact_observation(canonical_fact_id,entity_id,parameter_id,observation_date,"
                "value_numeric,unit,domain,canonical_metadata) "
                "VALUES (:fact_id,:entity_id,:parameter_id,DATE '2024-12-31',:value,'TWh','Hydropower',CAST(:metadata AS jsonb)) "
                "ON CONFLICT (canonical_fact_id) DO NOTHING"),
                {"fact_id": fact_id, "entity_id": MOYNAK_ENTITY_ID,
                 "parameter_id": HYDROPOWER_GENERATION_PARAMETER_ID,
                 "value": record["value"], "metadata": json.dumps(metadata, ensure_ascii=False)})
            conn.execute(sql_text(
                "INSERT INTO fact_provenance(canonical_fact_id,asset_id,source_id,evidence_id,validation_score,metadata) "
                "VALUES (:fact_id,:asset_id,'src_samruk_energy',:evidence_id,1.0,CAST(:metadata AS jsonb)) "
                "ON CONFLICT (canonical_fact_id,asset_id,evidence_id) DO NOTHING"),
                {"fact_id": fact_id, "asset_id": asset_id,
                 "evidence_id": record["evidence_block_id"],
                 "metadata": json.dumps({"source_url": record["source_url"],
                                         "source_sha256": asset.sha256,
                                         "source_record_id": record["record_id"]})})
    finally:
        engine.dispose()
    return {"canonical_fact_id": fact_id, "entity_id": MOYNAK_ENTITY_ID,
            "source_asset_id": asset_id, "value_TWh": record["value"],
            "period": "2024", "already_present": existing is not None}


def load_korem_awards_to_dwh(asset_id: str) -> dict:
    """Publish exact 2026 KOREM winners as auction projects, never operating HPPs."""
    normalized = settings.bronze_dir / "normalized" / "public_hydro_facts" / f"{asset_id}.json"
    payload = json.loads(normalized.read_text(encoding="utf-8"))
    asset = AssetCatalog().find_asset(asset_id)
    if (payload.get("source_profile") != "korem-hydro-auctions"
            or payload.get("source_asset_id") != asset_id
            or payload.get("source_sha256") != asset.sha256):
        raise ValueError("KOREM_NORMALIZED_ASSET_REQUIRED")
    records = payload.get("records") or []
    if (len(records) != 5 or len({r.get("subject_label") for r in records}) != 5
            or any(r.get("record_type") != "HYDRO_AUCTION_AWARD"
                   or r.get("status") != "REPORTED_WINNER"
                   or r.get("period") != "2026-05-22"
                   or not r.get("evidence_block_id") for r in records)
            or abs(sum(float(r["capacity_MW"]) for r in records) - 21.5) > 1e-8):
        raise ValueError("KOREM_AWARD_EVIDENCE_INCOMPLETE")
    database_url = DWHConfig.from_env().database_url.replace(
        "postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(database_url, pool_pre_ping=True)
    metrics = (("auction_award_capacity", "capacity_MW", "MW"),
               ("auction_award_price", "auction_price_KZT_per_kWh", "KZT/kWh"))
    inserted = 0
    try:
        with engine.begin() as conn:
            conn.execute(sql_text(
                "INSERT INTO dim_source(source_id,source_name,source_type,base_url,metadata) "
                "VALUES ('src_korem','KOREM','public_web','https://www.korem.kz',CAST(:metadata AS jsonb)) "
                "ON CONFLICT (source_id) DO NOTHING"),
                {"metadata": json.dumps({"source_profile": "korem-hydro-auctions"})})
            conn.execute(sql_text(
                "INSERT INTO dim_document(asset_id,source_id,original_filename,source_url,"
                "detected_format,detected_mime_type,sha256,bronze_path,retrieved_at,metadata) "
                "VALUES (:asset_id,'src_korem',:filename,:url,:format,:mime,:sha,:path,"
                ":retrieved_at,CAST(:metadata AS jsonb)) ON CONFLICT (asset_id) DO NOTHING"),
                {"asset_id": asset_id, "filename": asset.original_filename,
                 "url": asset.source_url, "format": asset.detected_format.value,
                 "mime": asset.detected_mime, "sha": asset.sha256,
                 "path": asset.stored_path, "retrieved_at": asset.retrieved_at,
                 "metadata": json.dumps({"source_profile": "korem-hydro-auctions"})})
            for parameter_name, _, unit in metrics:
                parameter_id = "param_" + hashlib.sha256(
                    f"HydropowerAuction|{parameter_name}".encode()).hexdigest()[:32]
                conn.execute(sql_text(
                    "INSERT INTO dim_parameter(parameter_id,domain,parameter_name,canonical_unit,value_type,metadata) "
                    "VALUES (:id,'HydropowerAuction',:name,:unit,'numeric',CAST(:metadata AS jsonb)) "
                    "ON CONFLICT (domain,parameter_name) DO NOTHING"),
                    {"id": parameter_id, "name": parameter_name, "unit": unit,
                     "metadata": json.dumps({"event_semantics": "auction_award",
                                             "project_status": "not_operating"})})
            for record in records:
                entity_id = "ent_" + hashlib.sha256(
                    f"KOREM|{asset.source_url}|2026-05-22|{record['subject_label']}".encode()).hexdigest()[:32]
                entity_name = f"2026 hydropower auction project — {record['subject_label']}"
                conn.execute(sql_text(
                    "INSERT INTO dim_entity(entity_id,entity_type,canonical_name,normalized_name,status,metadata) "
                    "VALUES (:id,'HydropowerAuctionProject',:name,:normalized,'PLANNED',CAST(:metadata AS jsonb)) "
                    "ON CONFLICT (entity_id) DO NOTHING"),
                    {"id": entity_id, "name": entity_name,
                     "normalized": entity_name.casefold(),
                     "metadata": json.dumps({"operator_name": record["subject_label"],
                                             "source_profile": "korem-hydro-auctions",
                                             "source_record_id": record["record_id"],
                                             "operational_status": "NOT_VERIFIED"})})
                for parameter_name, record_key, unit in metrics:
                    parameter_id = "param_" + hashlib.sha256(
                        f"HydropowerAuction|{parameter_name}".encode()).hexdigest()[:32]
                    fact_id = "fact_" + hashlib.sha256(
                        f"{record['record_id']}|{entity_id}|{parameter_name}".encode()).hexdigest()[:32]
                    existing = conn.execute(sql_text(
                        "SELECT value_numeric,unit,entity_id FROM fact_observation "
                        "WHERE canonical_fact_id=:id"), {"id": fact_id}).mappings().one_or_none()
                    if existing and (float(existing["value_numeric"]) != float(record[record_key])
                                     or existing["unit"] != unit or existing["entity_id"] != entity_id):
                        raise ValueError("KOREM_FACT_ID_COLLISION")
                    result = conn.execute(sql_text(
                        "INSERT INTO fact_observation(canonical_fact_id,entity_id,parameter_id,"
                        "observation_date,value_numeric,unit,domain,canonical_metadata) "
                        "VALUES (:fact,:entity,:parameter,DATE '2026-05-22',:value,:unit,"
                        "'HydropowerAuction',CAST(:metadata AS jsonb)) "
                        "ON CONFLICT (canonical_fact_id) DO NOTHING RETURNING canonical_fact_id"),
                        {"fact": fact_id, "entity": entity_id, "parameter": parameter_id,
                         "value": record[record_key], "unit": unit,
                         "metadata": json.dumps({"source_profile": "korem-hydro-auctions",
                                                 "source_record_id": record["record_id"],
                                                 "source_excerpt": record["source_excerpt"],
                                                 "award_status": "REPORTED_WINNER",
                                                 "event_date": "2026-05-22",
                                                 "project_operational_status": "NOT_VERIFIED"},
                                                ensure_ascii=False)})
                    inserted += int(result.scalar_one_or_none() is not None)
                    conn.execute(sql_text(
                        "INSERT INTO fact_provenance(canonical_fact_id,asset_id,source_id,evidence_id,"
                        "validation_score,metadata) VALUES (:fact,:asset,'src_korem',:evidence,1.0,"
                        "CAST(:metadata AS jsonb)) ON CONFLICT (canonical_fact_id,asset_id,evidence_id) DO NOTHING"),
                        {"fact": fact_id, "asset": asset_id,
                         "evidence": f"{record['evidence_block_id']}:{parameter_name}",
                         "metadata": json.dumps({"source_url": record["source_url"],
                                                 "source_sha256": asset.sha256,
                                                 "source_record_id": record["record_id"]})})
    finally:
        engine.dispose()
    return {"source_asset_id": asset_id, "awarded_projects": len(records),
            "canonical_facts": len(records) * len(metrics), "facts_added": inserted,
            "status": "SOURCE_REPORTED_AWARD_NOT_OPERATING_HPP"}
