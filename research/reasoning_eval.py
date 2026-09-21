"""Reasoning-Eval contracts; scores structured decisions, never hidden CoT."""
from __future__ import annotations

from typing import Any

RUBRIC = {
    "decomposition": 1.0,
    "evidence_requirements": 1.0,
    "tool_selection": 1.0,
    "entity_resolution": 1.0,
    "retrieval_plan": 1.0,
    "sufficiency": 2.0,
    "conflict_handling": 1.0,
    "grounded_synthesis": 1.0,
    "abstention": 1.0,
}


def build_cases(system_tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "case_id": "re-" + task["task_id"][3:],
            "snapshot_id": task["snapshot_id"],
            "query": task["query"],
            "expected_decision": task["expected"].get("decision", "SATISFIED"),
            "expected_tools": task["required_stores"],
            "rubric": RUBRIC,
        }
        for task in system_tasks
    ]


def score_case(case: dict[str, Any], prediction: dict[str, Any]) -> dict[str, Any]:
    checks = {
        "sufficiency": prediction.get("decision") == case["expected_decision"],
        "tool_selection": set(prediction.get("tools") or []) == set(case["expected_tools"]),
        "grounded_synthesis": bool(prediction.get("citations")) or not case["expected_tools"],
        "abstention": case["expected_decision"] not in {"INSUFFICIENT", "NOT_APPLICABLE"}
        or not bool(prediction.get("unsupported_claims")),
    }
    earned = sum(RUBRIC[name] for name, passed in checks.items() if passed)
    possible = sum(RUBRIC[name] for name in checks)
    return {"checks": checks, "score": earned, "possible": possible}

