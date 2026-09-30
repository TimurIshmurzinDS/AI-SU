"""Stricter semantic rendering instructions for v0.2.9."""
from __future__ import annotations

from typing import Any

from research.evidence_contract_v028 import (
    augment_messages as augment_v028_messages,
    corpus,
    project,
    retrieve,
)


def augment_messages(messages: list[dict[str, str]], task: dict[str, Any]) -> None:
    augment_v028_messages(messages, task)
    family = str(task.get("task_family") or (task.get("group") or {}).get("task_family") or "")
    instructions = {
        "hpp_topology": (
            "Render answer exactly as river_relations=<comma-separated names or none>;"
            "reservoir_relations=<comma-separated names or none>;blockers=<comma-separated exact tokens or none>. "
            "Never emit field labels without values. A proven river or reservoir makes decision SATISFIED even if "
            "other blockers remain; decision is INSUFFICIENT only when both relation lists are empty."
        ),
        "hpp_hydrology_closure": (
            "Render answer exactly as station_roles=<comma-separated exact roles or none>;"
            "blockers=<comma-separated exact tokens or none>. Never emit an empty repeated role label. "
            "Any supplied relevant station makes decision SATISFIED; otherwise decision is INSUFFICIENT."
        ),
        "generation_resolution": (
            "If generation fact_count is null or absent, decision is INSUFFICIENT and answer must be exactly "
            "generation evidence absent. Never convert null/absent to numeric zero. Otherwise copy every supplied "
            "generation field exactly."
        ),
        "conflict_control": (
            "Decision must be CONFLICTING. Describe the disagreement without repeating raw numeric values in answer."
        ),
    }
    instruction = instructions.get(family)
    if instruction:
        messages[-1]["content"] += (
            "\nTask-specific contract v0.2.9: " + instruction
            + " Return exactly four JSON keys and stop immediately after the closing brace."
        )
