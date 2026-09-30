"""Replay a persisted water-resource query through current intent/sufficiency code."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.adaptive_evidence import (  # noqa: E402
    EvidenceRequirementAnalyzer,
    EvidenceSufficiencyController,
    as_json,
    evidence_items_from_bundle,
)
from backend.agent_hub.decision_pipeline import normalize_semantic_demand  # noqa: E402
from backend.agent_hub.evidence_contract import (  # noqa: E402
    build_evidence_state,
    safe_evidence_response,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    persisted = json.loads(args.input.read_text(encoding="utf-8"))
    before = persisted["content_json"]
    question = before["question"]
    demand = normalize_semantic_demand(question, dict(before.get("demand") or {}))
    analysis = EvidenceRequirementAnalyzer().analyze(question, demand)
    requirements = analysis["requirements"]
    evidence = dict(before.get("evidence") or {})
    evidence_items = evidence_items_from_bundle(requirements, evidence)
    coverage = EvidenceSufficiencyController().evaluate(requirements, evidence_items)
    evidence["adaptive_evidence"] = {
        "query_intent": demand["intent"],
        "semantic_intents": demand["semantic_intents"],
        "allowed_conclusions": [
            "describe available water-resource objects and hydrological data",
            "summarize numeric and temporal coverage from retrieved evidence",
            "identify missing components required for a complete water balance",
        ],
        "requirements": as_json(requirements),
        "evidence_items": as_json(evidence_items),
        "coverage": as_json(coverage),
    }
    state = build_evidence_state(question, evidence)
    artifact = {
        "schema": "ai-energy-overview-intent-replay/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "query": question,
        "same_retrieval_bundle": True,
        "before": {
            "intent": (before.get("demand") or {}).get("intent"),
            "semantic_intents": (before.get("demand") or {}).get("semantic_intents"),
            "requirements": ((before.get("evidence") or {}).get("adaptive_evidence") or {}).get("requirements") or [],
            "coverage": ((before.get("evidence") or {}).get("adaptive_evidence") or {}).get("coverage") or {},
            "backend_decision": before.get("decision_state"),
            "final_rendered_output": persisted.get("content_markdown"),
        },
        "after": {
            "intent": demand["intent"],
            "semantic_intents": demand["semantic_intents"],
            "requirements": as_json(requirements),
            "evidence_items": as_json(evidence_items),
            "coverage": as_json(coverage),
            "backend_decision": coverage.decision.value,
            "deterministic_safe_output": safe_evidence_response(state),
        },
        "retrieval": {
            "sql_results": [
                {
                    "name": item.get("name"),
                    "purpose": item.get("purpose"),
                    "sql": item.get("sql"),
                    "row_count": (item.get("result") or {}).get("row_count"),
                }
                for item in (evidence.get("dwh") or {}).get("sql_results") or []
            ],
            "graph_search_count": len((evidence.get("graph") or {}).get("search_results") or []),
            "graph_neighborhood_count": len((evidence.get("graph") or {}).get("neighborhoods") or []),
            "graph_sparql_count": len((evidence.get("graph") or {}).get("sparql_results") or []),
            "evidence_item_count": len(evidence_items),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": args.output.as_posix(),
        "before_intent": artifact["before"]["intent"],
        "after_intent": artifact["after"]["intent"],
        "before_decision": artifact["before"]["backend_decision"],
        "after_decision": artifact["after"]["backend_decision"],
        "evidence_item_count": artifact["retrieval"]["evidence_item_count"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
