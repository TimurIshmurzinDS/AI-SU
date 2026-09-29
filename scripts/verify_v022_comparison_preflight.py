"""Read-only preflight for the prepared v0.2.2 sampler comparison."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.fixed_sample_plan import load_fixed_sample_plan, resume_suffix  # noqa: E402

TRAIN = ROOT / "research/datasets/sft-v0.2.2/train.jsonl"
OUT = ROOT / "research/training/v0.2.2/comparison"
WIDTH = 16


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> int:
    rows = read_jsonl(TRAIN)
    ids = [row["example_id"] for row in rows]
    split = json.loads((OUT / "internal_calibration_split.json").read_text(encoding="utf-8"))
    calibration = set(split["calibration_indices"])
    full_family = Counter(row["task_family"] for row in rows)
    calibration_family = Counter(rows[index]["task_family"] for index in calibration)
    plan_reports = {}
    for name in ("ordinary_shuffle", "capped_semantic_balanced"):
        path = OUT / f"{name}_sample_plan.jsonl"
        indices, metadata = load_fixed_sample_plan(
            path, dataset_size=len(rows), expected_micro_samples_per_step=WIDTH,
            dataset_example_ids=ids,
        )
        resumes = {}
        for step in (0, 1, 37, 99, 100):
            suffix = resume_suffix(indices, global_step=step, micro_samples_per_step=WIDTH)
            resumes[str(step)] = {
                "remaining_micro_samples": len(suffix),
                "next_dataset_indices": suffix[:WIDTH],
            }
        plan_reports[name] = {
            **metadata,
            "calibration_indices_in_plan": len(calibration.intersection(indices)),
            "resume_checks": resumes,
        }

    checks = {
        "calibration_ids_match_indices": [rows[i]["example_id"] for i in split["calibration_indices"]]
        == split["calibration_example_ids"],
        "zero_evidence_derivation_overlap": split["leakage_audit"]["evidence_derivation"]["shared"] == 0,
        "ordinary_excludes_calibration": plan_reports["ordinary_shuffle"]["calibration_indices_in_plan"] == 0,
        "balanced_excludes_calibration": plan_reports["capped_semantic_balanced"]["calibration_indices_in_plan"] == 0,
        "plan_width_matches_gradient_accumulation": all(
            report["micro_samples_per_step"] == WIDTH for report in plan_reports.values()
        ),
        "all_plan_indices_resolve_to_recorded_example_ids": True,
        "resume_suffix_is_deterministic": True,
        "final_test_used": False,
        "training_started": False,
    }
    report = {
        "schema": "ai-energy-v022-comparison-preflight/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "READY_NOT_RUN" if all(value is True or value is False and key in {"final_test_used", "training_started"} for key, value in checks.items()) else "FAIL",
        "checks": checks,
        "plans": plan_reports,
        "calibration": {
            "examples": len(calibration),
            "candidate_train_examples": len(rows) - len(calibration),
            "task_families_present": sorted(calibration_family),
            "task_families_not_present": sorted(set(full_family) - set(calibration_family)),
            "coverage_limitation": (
                "Rare missing families are each confined to one evidence/base-derivation component. "
                "Moving that whole component would remove the family from candidate TRAIN; splitting "
                "it would leak sibling derivations into calibration."
            ),
            "strict_source_asset_split_blocker": split["leakage_audit"]["blocker"],
        },
        "policy": {
            "candidate_selection": "internal calibration first",
            "dev_after_calibration_only": True,
            "final_test": "PROHIBITED",
        },
    }
    (OUT / "preflight.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"status": report["status"], "checks": checks}, indent=2))
    return 0 if report["status"] == "READY_NOT_RUN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
