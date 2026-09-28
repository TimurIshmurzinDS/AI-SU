"""Build a read-only diagnostic sample from completed checkpoint-300 DEV outputs."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "research/runs/finetuned-dev/checkpoint-300/raw_predictions_dev.jsonl"
OUTPUT = ROOT / "research/experiments/v0.2.1/checkpoint300_dev_diagnostic_sample.json"
ALLOWED_DECISIONS = {"SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"}


def classify(row: dict[str, Any]) -> tuple[str, str, list[str]]:
    prediction = row["prediction"]
    score = row["score"]
    failed = [
        key for key in (
            "decision_correct", "answer_correct", "entity_resolution_correct",
            "store_selection_correct", "retrieval_success", "provenance_correct",
            "numerical_correct", "temporal_correct", "semantic_correct", "relation_correct", "faithful",
        ) if score.get(key) == 0
    ]
    if "NON_JSON_MODEL_OUTPUT" in (prediction.get("unsupported_claims") or []):
        kind = "EMPTY/TRUNCATED_OUTPUT" if row["raw_response"].lstrip().startswith("{") else "FORMAT_PARSE_ERROR"
        reason = "generation ended before a complete JSON object; parser applied NON_JSON_MODEL_OUTPUT fallback"
    elif prediction.get("decision") not in ALLOWED_DECISIONS:
        kind = "DECISION_SCHEMA_ERROR"
        reason = f"decision={prediction.get('decision')!r} is outside the frozen decision enum"
    elif prediction.get("decision") != row["expected"].get("decision"):
        if prediction.get("decision") == "NOT_APPLICABLE":
            kind = "OVERFIT_TEMPLATE"
            reason = (
                f"repeated NOT_APPLICABLE template replaced expected decision={row['expected'].get('decision')}; "
                "the response also uses template-like/fabricated store or citation identifiers where present"
            )
        else:
            kind = "CONTENT_ERROR"
            reason = f"decision={prediction.get('decision')!r} differs from expected={row['expected'].get('decision')!r}"
    elif row["arm"].startswith("E_") and (
        score.get("provenance_correct") == 0 or score.get("store_selection_correct") == 0
        or score.get("semantic_correct") == 0
    ):
        kind = "EVIDENCE_IGNORE"
        reason = "evidence was retrieved but citations/stores/required semantic fields were not preserved correctly"
    elif score.get("answer_correct") == 0:
        kind = "CONTENT_ERROR"
        reason = "decision may match, but one or more expected entity/numeric/temporal/semantic fields are absent or wrong"
    else:
        kind = "OTHER"
        reason = "zero-valued component is not covered by the primary deterministic categories"
    return kind, reason, failed


def main() -> int:
    rows = [json.loads(line) for line in INPUT.read_text(encoding="utf-8").splitlines() if line]
    by_task: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(row["task_id"], {})[row["arm"]] = row
    sample = []
    taxonomy: Counter[str] = Counter()
    for task_id, arms in list(by_task.items())[:10]:
        first = next(iter(arms.values()))
        item = {
            "task_id": task_id,
            "prompt_task_type": {"category": first["category"], "task_family": first["task_family"]},
            "expected_fields": first["expected"],
        }
        for label, arm in (("D", "D_QLORA_NO_EVIDENCE"), ("E", "E_QLORA_EVIDENCE_PIPELINE")):
            row = arms[arm]
            kind, reason, failed = classify(row)
            taxonomy[kind] += 1
            item[label] = {
                "raw_response": row["raw_response"],
                "parsed_fields": row["prediction"],
                "score": row["score"],
                "failed_checks_causing_zero": failed,
                "failure_class": kind,
                "exact_reason": reason,
            }
        sample.append(item)
    payload = {
        "schema": "ai-energy-checkpoint-diagnostic/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY_POST_HOC",
        "source": str(INPUT.relative_to(ROOT)).replace("\\", "/"),
        "checkpoint": 300,
        "sample_task_pairs": len(sample),
        "raw_outputs": len(sample) * 2,
        "failure_taxonomy": dict(taxonomy),
        "contract_changed": False,
        "fixes_applied": False,
        "sample": sample,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "failure_taxonomy": dict(taxonomy)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
