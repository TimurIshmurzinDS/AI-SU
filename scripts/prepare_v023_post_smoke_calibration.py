"""Create a TRAIN-only calibration split not exposed by the v0.2.3 smoke plan."""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.prepare_v022_sampler_comparison import (  # noqa: E402
    choose_calibration,
    components,
    lineage_ids,
)


TRAIN = ROOT / "research/datasets/sft-v0.2.3/train.jsonl"
PLAN = ROOT / "research/training/v0.2.3/ordinary_smoke_100_sample_plan.jsonl"
OUTPUT = ROOT / "research/training/v0.2.3/post_smoke_internal_calibration_split.json"
SPLIT_KEYS = ("evidence_ids", "base_example_sha256")


def main() -> int:
    rows = [json.loads(line) for line in TRAIN.read_text(encoding="utf-8").splitlines() if line]
    plan = [json.loads(line) for line in PLAN.read_text(encoding="utf-8").splitlines() if line]
    trained = {index for item in plan for index in item["dataset_indices"]}
    trained_lineage = set().union(*(lineage_ids(rows[index], SPLIT_KEYS) for index in trained))
    eligible = [
        index for index, row in enumerate(rows)
        if index not in trained and not (lineage_ids(row, SPLIT_KEYS) & trained_lineage)
    ]
    eligible_rows = [rows[index] for index in eligible]
    selected_local = choose_calibration(eligible_rows, components(eligible_rows, SPLIT_KEYS))
    selected = [eligible[index] for index in selected_local]
    selected_lineage = set().union(*(lineage_ids(rows[index], SPLIT_KEYS) for index in selected))
    overlap = trained_lineage & selected_lineage
    if overlap:
        raise RuntimeError(f"SMOKE_CALIBRATION_LINEAGE_OVERLAP:{len(overlap)}")
    payload = {
        "schema": "ai-energy-v023-post-smoke-calibration-split/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_dataset": TRAIN.relative_to(ROOT).as_posix(),
        "source_dataset_sha256": hashlib.sha256(TRAIN.read_bytes()).hexdigest(),
        "smoke_sample_plan": PLAN.relative_to(ROOT).as_posix(),
        "smoke_sample_plan_sha256": hashlib.sha256(PLAN.read_bytes()).hexdigest(),
        "smoke_indices": len(trained),
        "eligible_unseen_indices": len(eligible),
        "calibration_count": len(selected),
        "calibration_indices": selected,
        "calibration_example_ids": [rows[index]["example_id"] for index in selected],
        "distribution": {
            "domain": dict(Counter(rows[index]["domain"] for index in selected)),
            "task_family": dict(Counter(rows[index]["task_family"] for index in selected)),
            "decision": dict(Counter(rows[index]["response"]["decision"] for index in selected)),
        },
        "leakage_audit": {
            "dataset_index_overlap": len(trained & set(selected)),
            "evidence_or_base_derivation_overlap": len(overlap),
            "dev_used": False,
            "final_test_used": False,
        },
        "policy": (
            "Selected only after smoke completion from TRAIN rows not sampled by smoke and not "
            "sharing evidence_id/base_example_sha256 lineage with any sampled row."
        ),
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "path": OUTPUT.relative_to(ROOT).as_posix(),
        "calibration_count": len(selected),
        "eligible_unseen_indices": len(eligible),
        "leakage_audit": payload["leakage_audit"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
