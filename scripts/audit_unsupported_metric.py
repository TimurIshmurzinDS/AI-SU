"""Explain the legacy unsupported-assertion metric and freeze a manual sample."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "research/runs/baseline-v0.2/raw_predictions_test.jsonl"
DEFAULT_OUTPUT = ROOT / "research/experiments/v0.2.1/unsupported_metric_audit.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--sample-size", type=int, default=20)
    args = parser.parse_args()
    rows = [row for row in read_jsonl(args.input) if row.get("arm") == "C_BASE_EVIDENCE_PIPELINE"]
    flagged = [row for row in rows if (row.get("score") or {}).get("unsupported_assertion_count", 0) > 0]
    causes = Counter()
    sample = []
    for row in flagged:
        prediction = row.get("prediction") or {}
        self_reported = list(prediction.get("unsupported_claims") or [])
        missing_citation = (
            prediction.get("decision") == "SATISFIED"
            and not set(prediction.get("citations") or []) & set(row.get("retrieved_evidence_ids") or [])
        )
        if self_reported:
            causes["MODEL_SELF_REPORTED_LIMITATION_COUNTED_AS_ASSERTION"] += 1
        if missing_citation:
            causes["SATISFIED_WITHOUT_MATCHING_CITATION"] += 1
        if len(sample) < args.sample_size:
            sample.append({
                "task_id": row["task_id"],
                "raw_response": row.get("raw_response"),
                "model_self_reported_unsupported_claims": self_reported,
                "missing_matching_citation": missing_citation,
                "legacy_unsupported_count": (row.get("score") or {}).get("unsupported_assertion_count"),
                "manual_determination": (
                    "FALSE_POSITIVE_IF_ONLY_SELF_REPORT: the legacy implementation counted the model's "
                    "diagnostic unsupported_claims array as assertions made by the answer. Re-score against "
                    "claim citations and supplied evidence."
                ),
            })
    payload = {
        "schema": "ai-energy-unsupported-metric-audit/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "legacy_arm": "C_BASE_EVIDENCE_PIPELINE",
        "legacy_rows": len(rows),
        "legacy_flagged_rows": len(flagged),
        "legacy_rate": len(flagged) / len(rows) if rows else 0.0,
        "root_cause_counts": dict(causes),
        "manual_sample_size": len(sample),
        "manual_sample": sample,
        "finding": (
            "The legacy metric is invalid as an unsupported-assertion estimate because it initializes the "
            "count from len(prediction.unsupported_claims). That field is a model self-diagnostic, not an "
            "assertion in the answer. The v0.2.1 scorer ignores it for penalties and audits answer claims, "
            "citations, supplied evidence, numbers, entity relations, causality, and generalization instead."
        ),
        "benchmark_changed": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in (
        "legacy_rows", "legacy_flagged_rows", "legacy_rate", "root_cause_counts", "manual_sample_size"
    )}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
