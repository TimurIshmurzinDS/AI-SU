"""Additional deterministic projection for v0.2.7 source-registry questions."""
from __future__ import annotations

import json
from typing import Any

from research.semantic_evidence_projection_v026 import project_hpp_evidence


def project_evidence(task: dict[str, Any], evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    projected = project_hpp_evidence(task, evidence)
    if projected is not evidence:
        return projected
    query = str(task.get("query") or "").lower()
    if "measured ingestion state" not in query or len(evidence) != 1:
        return evidence
    source = evidence[0]
    if not str(source.get("evidence_id") or "").startswith("source:"):
        return evidence
    try:
        payload = json.loads(str(source.get("content") or ""))
    except json.JSONDecodeError:
        return evidence
    result = {
        "source_id": payload.get("source_id"),
        "asset_count": payload.get("asset_count"),
        "status": payload.get("status"),
    }
    item = dict(source)
    item["stores"] = list(task.get("required_stores") or source.get("stores") or [])
    item["content"] = json.dumps(result, ensure_ascii=False, sort_keys=True)
    item["projection"] = "SOURCE_REGISTRY_STATE_V027"
    return [item]
