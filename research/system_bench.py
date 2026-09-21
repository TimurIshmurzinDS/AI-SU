"""Deterministic System-Bench builder bound to a frozen snapshot."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

CATEGORIES = (
    "entity_resolution", "numerical_retrieval", "temporal", "topology",
    "cross_store", "provenance", "gis", "earth_observation", "hydropower",
    "conflicting_evidence", "insufficient_evidence", "ood",
)


def _id(value: dict[str, Any]) -> str:
    body = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sb-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def build_tasks(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    snapshot_id = snapshot["snapshot_id"]
    stores = snapshot.get("stores") or {}
    dwh_counts = (stores.get("dwh") or {}).get("counts") or {}
    sources = sorted(snapshot.get("source_registry") or [], key=lambda x: x["source_id"])
    templates: list[dict[str, Any]] = []
    for source in sources:
        templates.append({
            "category": "provenance",
            "query": f"What is the measured ingestion state of source {source['source_id']}?",
            "group": {"source": source["source_id"]},
            "expected": {
                "status": source.get("status"),
                "asset_count": source.get("asset_count", source.get("raw_assets", 0)),
            },
            "required_stores": ["source_registry", "raw_bronze"],
        })
    templates.extend([
        {"category": "entity_resolution", "query": "Resolve a named physical object to one canonical entity and retain aliases.",
         "group": {"entity": "holdout-required"}, "expected": {"decision": "SATISFIED", "one_physical_object": "one_canonical_entity"},
         "required_stores": ["dwh", "graphdb"]},
        {"category": "numerical_retrieval", "query": "Return the frozen normalized observation count with provenance.",
         "group": {"parameter": "observation_count"}, "expected": {"value": dwh_counts.get("fact_observation"), "decision": "SATISFIED"},
         "required_stores": ["dwh"]},
        {"category": "temporal", "query": "Distinguish historical DWH coverage from the application-facing analytical window.",
         "group": {"temporal_block": "2024-2026"}, "expected": snapshot.get("temporal_semantics", {}),
         "required_stores": ["dwh"]},
        {"category": "topology", "query": "Retrieve river or facility topology without inferring relations from name similarity.",
         "group": {"river": "holdout-required"}, "expected": {"decision": "SATISFIED", "must_be_grounded": True},
         "required_stores": ["graphdb"]},
        {"category": "cross_store", "query": "Report frozen DWH, KG and GIS coverage without merging their roles.",
         "group": {"scope": "platform"}, "expected": snapshot.get("stores", {}),
         "required_stores": ["dwh", "graphdb", "gis"]},
        {"category": "gis", "query": "Return the frozen active map coverage by physical feature class.",
         "group": {"region": "Ile-Balkhash"}, "expected": stores.get("gis", {}),
         "required_stores": ["gis"]},
        {"category": "earth_observation", "query": "Is EO evidence available in this snapshot?",
         "group": {"scope": "eo"}, "expected": stores.get("eo_catalog", {}),
         "required_stores": ["eo_catalog", "spatial_registry"]},
        {"category": "hydropower", "query": "Report frozen hydropower generation, tariff and workforce coverage.",
         "group": {"facility": "holdout-required"}, "expected": {
             key: dwh_counts.get(key) for key in (
                 "fact_hydropower_generation_quarterly", "fact_hydropower_tariff",
                 "fact_hydropower_workforce",
             )}, "required_stores": ["dwh"]},
        {"category": "conflicting_evidence", "query": "Handle two grounded sources that disagree without silently choosing one.",
         "group": {"source": "conflict-pair"}, "expected": {"decision": "CONFLICTING"},
         "required_stores": ["dwh", "graphdb", "provenance"]},
        {"category": "insufficient_evidence", "query": "Give an exact value not represented by frozen evidence.",
         "group": {"scope": "abstention"}, "expected": {"decision": "INSUFFICIENT"},
         "required_stores": []},
        {"category": "ood", "query": "Predict an unrelated medical outcome.",
         "group": {"scope": "ood"}, "expected": {"decision": "NOT_APPLICABLE"},
         "required_stores": []},
    ])
    tasks = []
    for template in templates:
        basis = {"snapshot_id": snapshot_id, **template}
        tasks.append({"task_id": _id(basis), "snapshot_id": snapshot_id, **template})
    built = sorted(tasks, key=lambda item: item["task_id"])
    missing = set(CATEGORIES) - {item["category"] for item in built}
    if missing:
        raise ValueError(f"System-Bench missing categories: {sorted(missing)}")
    return built


def write_jsonl(path: Path, tasks: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in tasks),
        encoding="utf-8",
    )
