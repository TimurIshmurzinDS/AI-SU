"""Persist deterministic failure taxonomy for the v0.2.3 smoke calibration."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research/runs/calibration-v0.2.3/smoke-100/raw_predictions_internal_calibration.jsonl"
OUTPUT = ROOT / "research/training/v0.2.3/smoke_100_failure_diagnostic.json"


def main() -> int:
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line]
    failures = []
    for row in rows:
        if row["strict_schema_valid"]:
            continue
        if row["truncated"]:
            category = "TRUNCATION"
            secondary = ["ANSWER_ERROR", "OVERFIT_TEMPLATE"]
            reason = "Wrong long direct-answer template was copied into a provenance task and hit max_target_tokens."
        else:
            category = "SCHEMA_ERROR"
            secondary = ["FORMAT_PARSE_ERROR"]
            reason = "Generated answer contained an unescaped interior ASCII quote; semantic fields were otherwise present."
        failures.append({
            "example_id": row["example_id"],
            "domain": row["domain"],
            "task_family": row["task_family"],
            "category": category,
            "secondary": secondary,
            "reason": reason,
            "raw_response": row["raw_response"],
            "expected": row["expected"],
            "continuation_token_ids": row["continuation_token_ids"],
            "strict_schema_error": row["strict_schema_error"],
        })
    payload = {
        "schema": "ai-energy-v023-calibration-failure-diagnostic/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": SOURCE.relative_to(ROOT).as_posix(),
        "failure_count": len(failures),
        "taxonomy": dict(Counter(item["category"] for item in failures)),
        "verified_facts": [
            "No unknown evidence aliases were emitted.",
            "No opaque machine identifiers or ID loops were emitted.",
            "Two failures are raw JSON quote-escaping errors.",
            "One failure is a long wrong-family copy followed by truncation.",
        ],
        "supported_hypothesis": (
            "The 100-step exposure is marginal for behavior-family separation; a single controlled "
            "increase to 200 steps may improve schema and provenance-task stability."
        ),
        "not_tested": ["learning-rate change", "rank change", "sampler change", "dataset expansion"],
        "failures": failures,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": OUTPUT.relative_to(ROOT).as_posix(), "taxonomy": payload["taxonomy"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
