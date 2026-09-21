"""Build deterministic snapshot-bound examples with concise decision traces."""
from __future__ import annotations

from typing import Any

FORBIDDEN_FIELDS = {"chain_of_thought", "hidden_reasoning", "scratchpad"}


def build_examples(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    examples = []
    for task in sorted(tasks, key=lambda item: item["task_id"]):
        expected = task.get("expected") or {}
        examples.append({
            "example_id": "ds-" + task["task_id"][3:],
            "snapshot_id": task["snapshot_id"],
            "query": task["query"],
            "requirements": [task["category"]],
            "canonical_entities": [],
            "available_stores": task["required_stores"],
            "tool_plan": [{"store": store, "operation": "retrieve"} for store in task["required_stores"]],
            "retrieved_evidence": [],
            "sufficiency": expected.get("decision", "SATISFIED"),
            "decision": {"status": expected.get("decision", "SATISFIED"), "expected": expected},
            "grounded_answer": None,
            "citations": [],
            "split_group": task.get("group") or {},
        })
    return examples


def validate_examples(examples: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for item in examples:
        example_id = str(item.get("example_id") or "")
        if not example_id or example_id in seen:
            errors.append(f"duplicate or empty example_id: {example_id}")
        seen.add(example_id)
        forbidden = FORBIDDEN_FIELDS.intersection(item)
        if forbidden:
            errors.append(f"{example_id}: forbidden fields {sorted(forbidden)}")
        if not item.get("snapshot_id"):
            errors.append(f"{example_id}: missing snapshot_id")
    return errors

