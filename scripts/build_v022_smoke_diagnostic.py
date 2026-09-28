"""Build the read-only v0.2.2 smoke DEV diagnostic sample.

This script never invokes inference or changes the frozen evaluator.  It only
classifies already completed raw predictions from the 75-step smoke run.
"""
from __future__ import annotations

import json
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "research/runs/finetuned-dev-v0.2.2/smoke-75/raw_predictions_dev.jsonl"
DEFAULT_OUTPUT = ROOT / "research/training/v0.2.2/smoke_75_dev_diagnostic.json"
ALLOWED_DECISIONS = {"SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"}
CHECKS = (
    "decision_correct", "answer_correct", "entity_resolution_correct",
    "store_selection_correct", "retrieval_success", "provenance_correct",
    "numerical_correct", "temporal_correct", "semantic_correct",
    "relation_correct", "faithful",
)


def classify(row: dict[str, Any]) -> tuple[str, str, list[str]]:
    prediction = row["prediction"]
    score = row["score"]
    failed = [key for key in CHECKS if score.get(key) == 0]
    unsupported = prediction.get("unsupported_claims") or []
    if "NON_JSON_MODEL_OUTPUT" in unsupported:
        raw = row["raw_response"].lstrip()
        if raw.startswith("{"):
            return (
                "EMPTY/TRUNCATED_OUTPUT",
                "generation reached the frozen output-token boundary before completing the JSON object",
                failed,
            )
        return "FORMAT_PARSE_ERROR", "raw response is not a JSON object", failed
    decision = prediction.get("decision")
    expected = row["expected"].get("decision")
    if decision not in ALLOWED_DECISIONS:
        return "DECISION_SCHEMA_ERROR", f"decision={decision!r} is outside the frozen enum", failed
    if decision != expected:
        if row["arm"].startswith("D_") and decision == "NOT_APPLICABLE":
            return (
                "OVERFIT_TEMPLATE",
                f"no-evidence response collapsed to NOT_APPLICABLE instead of expected={expected!r}",
                failed,
            )
        return "CONTENT_ERROR", f"decision={decision!r} differs from expected={expected!r}", failed
    if row["arm"].startswith("E_") and any(score.get(key) == 0 for key in (
        "provenance_correct", "store_selection_correct", "semantic_correct"
    )):
        return (
            "EVIDENCE_IGNORE",
            "retrieved evidence was not preserved in citations/stores/semantic answer fields",
            failed,
        )
    if score.get("answer_correct") == 0:
        return "CONTENT_ERROR", "expected answer fields are absent or incorrect", failed
    return "OTHER", "a secondary frozen-score component is zero", failed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--checkpoint", type=int, default=75)
    args = parser.parse_args()
    input_path = args.input if args.input.is_absolute() else ROOT / args.input
    output_path = args.output if args.output.is_absolute() else ROOT / args.output
    rows = [json.loads(line) for line in input_path.read_text(encoding="utf-8").splitlines() if line]
    by_task: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(row["task_id"], {})[row["arm"]] = row

    sample: list[dict[str, Any]] = []
    taxonomy: Counter[str] = Counter()
    for task_id, arms in list(by_task.items())[:10]:
        first = next(iter(arms.values()))
        item: dict[str, Any] = {
            "task_id": task_id,
            "prompt_task_type": {
                "category": first["category"],
                "task_family": first["task_family"],
            },
            "expected_fields": first["expected"],
        }
        for label, arm in (("D", "D_QLORA_NO_EVIDENCE"), ("E", "E_QLORA_EVIDENCE_PIPELINE")):
            row = arms[arm]
            kind, reason, failed = classify(row)
            taxonomy[kind] += 1
            item[label] = {
                "raw_response": row["raw_response"],
                "parsed_fields": row["prediction"],
                "failed_checks_causing_zero": failed,
                "failure_class": kind,
                "exact_reason": reason,
            }
        sample.append(item)

    all_taxonomy = Counter(classify(row)[0] for row in rows)
    payload = {
        "schema": "ai-energy-checkpoint-diagnostic/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY_POST_HOC",
        "source": input_path.relative_to(ROOT).as_posix(),
        "checkpoint": args.checkpoint,
        "sample_task_pairs": len(sample),
        "sample_raw_outputs": len(sample) * 2,
        "sample_failure_taxonomy": dict(taxonomy),
        "all_52_failure_taxonomy": dict(all_taxonomy),
        "contract_changed": False,
        "fixes_applied_during_dev": False,
        "sample": sample,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": output_path.relative_to(ROOT).as_posix(),
        "sample": dict(taxonomy),
        "all": dict(all_taxonomy),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
