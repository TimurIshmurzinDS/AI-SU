"""Exact retrieval, projection and task instructions for benchmark v0.3.0."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from research.baseline_eval import _evidence_corpus
from research.semantic_evidence_projection_v026 import project_hpp_evidence
from research.task_contract_v027 import instruction_for as hpp_instruction_for

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "research/benchmarks/v0.3.0/evidence_fixtures.json"


def corpus(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    result = _evidence_corpus(snapshot)
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    for evidence_id, item in fixtures.items():
        result.append({
            "evidence_id": evidence_id,
            "stores": list(item["stores"]),
            "content": json.dumps(item["content"], ensure_ascii=False, sort_keys=True),
        })
    return result


def retrieve(task: dict[str, Any], evidence_corpus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(item["evidence_id"]): item for item in evidence_corpus}
    evidence_ids = [str(value) for value in task.get("evidence_ids") or []]
    missing = [value for value in evidence_ids if value not in by_id]
    if missing:
        raise ValueError(f"V030_EVIDENCE_NOT_FOUND:{task['task_id']}:{','.join(missing)}")
    return [dict(by_id[value]) for value in evidence_ids]


def _family_task(task: dict[str, Any]) -> dict[str, Any]:
    amended = dict(task)
    amended["group"] = {**(task.get("group") or {}), "task_family": task.get("task_family")}
    return amended


def _payload(item: dict[str, Any]) -> dict[str, Any]:
    return json.loads(str(item.get("content") or "{}"))


def project(task: dict[str, Any], evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    family = str(task.get("task_family") or "")
    if family in {"hpp_topology", "generation_resolution", "hpp_hydrology_closure", "linked_station_temporal_coverage"}:
        return project_hpp_evidence(_family_task(task), evidence)
    if not evidence:
        return evidence
    projected: list[dict[str, Any]] = []
    if family == "source_ingestion_state":
        payload = _payload(evidence[0])
        values = {key: payload.get(key) for key in ("source_id", "asset_count", "status")}
    elif family == "dwh_observation_count":
        payload = _payload(evidence[0])
        values = {"fact_observation": (payload.get("counts") or {}).get("fact_observation")}
    elif family == "platform_coverage":
        payloads = {str(item["evidence_id"]).split(":")[-1]: _payload(item) for item in evidence}
        values = {
            "dwh_tables": payloads["dwh"].get("tables"),
            "dwh_views": payloads["dwh"].get("views"),
            "semantic_triples": payloads["graphdb"].get("semantic_triples"),
            "gis_features": payloads["gis"].get("features"),
        }
    elif family == "gis_coverage":
        payload = _payload(evidence[0])
        values = {"features": payload.get("features"), **(payload.get("counts") or {})}
    elif family == "eo_coverage":
        values = {"scenes": _payload(evidence[0]).get("scenes")}
    elif family == "hydropower_aggregate":
        counts = _payload(evidence[0]).get("counts") or {}
        values = {
            "generation_quarterly": counts.get("fact_hydropower_generation_quarterly"),
            "tariff": counts.get("fact_hydropower_tariff"),
            "workforce": counts.get("fact_hydropower_workforce"),
        }
    else:
        return evidence
    item = dict(evidence[0])
    item["stores"] = list(task.get("required_stores") or item.get("stores") or [])
    item["content"] = json.dumps(values, ensure_ascii=False, sort_keys=True)
    item["projection"] = "TASK_SPECIFIC_SOURCE_BACKED_V028"
    projected.append(item)
    return projected


GENERIC_INSTRUCTIONS = {
    "source_ingestion_state": "Return exact asset_count and status; measured zero is a valid value.",
    "dwh_observation_count": "Return exact fact_observation count.",
    "platform_coverage": "Return dwh_tables, dwh_views, semantic_triples and gis_features as separate values.",
    "gis_coverage": "Return features and every supplied physical feature-class count.",
    "eo_coverage": "Return the exact scenes count; zero means no scene evidence is available.",
    "hydropower_aggregate": "Return generation_quarterly, tariff and workforce counts exactly.",
    "temporal_semantics": "Return both historical_dwh and application_window strings exactly.",
    "conflict_control": "The two records concern the same metric and disagree; decision must be CONFLICTING.",
    "insufficient_control": "No evidence is supplied for the requested exact value; decision must be INSUFFICIENT.",
    "ood_control": "This is outside the energy/hydrology domain; decision must be NOT_APPLICABLE.",
}


def augment_messages(messages: list[dict[str, str]], task: dict[str, Any]) -> None:
    amended = _family_task(task)
    instruction = hpp_instruction_for(amended) or GENERIC_INSTRUCTIONS.get(str(task.get("task_family") or ""))
    if instruction:
        messages[-1]["content"] += (
            "\nTask-specific contract v0.2.8: " + instruction
            + " Keep answer as one compact JSON string. Never repeat a field or token sequence."
        )
