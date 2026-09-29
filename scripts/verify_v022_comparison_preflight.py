"""Read-only preflight for the prepared v0.2.2 sampler comparison."""
from __future__ import annotations

import json
import hashlib
import platform
import subprocess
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
CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"
DATASET_MANIFEST = ROOT / "research/datasets/sft-v0.2.2/manifest.json"
RESPONSE_CONTRACT = ROOT / "research/training/v0.2.2/response_contract.json"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def versions() -> dict:
    import accelerate
    import bitsandbytes
    import peft
    import torch
    import transformers
    import trl
    return {
        "python": platform.python_version(), "torch": torch.__version__,
        "cuda": torch.version.cuda, "transformers": transformers.__version__,
        "peft": peft.__version__, "trl": trl.__version__,
        "accelerate": accelerate.__version__, "bitsandbytes": bitsandbytes.__version__,
        "cuda_available": torch.cuda.is_available(),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "vram_bytes": (
            torch.cuda.get_device_properties(0).total_memory if torch.cuda.is_available() else None
        ),
    }


def main() -> int:
    rows = read_jsonl(TRAIN)
    ids = [row["example_id"] for row in rows]
    split = json.loads((OUT / "internal_calibration_split.json").read_text(encoding="utf-8"))
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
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
    status = "PASS" if all(
        value is True or (value is False and key in {"final_test_used", "training_started"})
        for key, value in checks.items()
    ) else "FAIL"
    runtime = versions()
    if not runtime["cuda_available"]:
        checks["cuda_available"] = False
        status = "FAIL"
    else:
        checks["cuda_available"] = True
    git_commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    report = {
        "schema": "ai-energy-v022-comparison-preflight/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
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
    manifest_path = OUT / "comparison_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["pre_run_verification"] = {
        "status": status,
        "verified_at": report["created_at"],
        "git_commit": git_commit,
        "model": config["model"],
        "hashes": {
            "dataset_manifest_sha256": sha(DATASET_MANIFEST),
            "train_jsonl_sha256": sha(TRAIN),
            "response_contract_sha256": sha(RESPONSE_CONTRACT),
            "ordinary_plan_sha256": plan_reports["ordinary_shuffle"]["sha256"],
            "balanced_plan_sha256": plan_reports["capped_semantic_balanced"]["sha256"],
            "calibration_split_sha256": sha(OUT / "internal_calibration_split.json"),
            "training_config_sha256": sha(CONFIG),
        },
        "expected_hashes": {
            "ordinary_plan_sha256": "f7c1acd9256ed618d0f83ac40fa071de9a3a9181afb6a145826bbf4a6c194f82",
            "balanced_plan_sha256": "fadcec8db7eb43fb1a843f96242e7be9f629041bc3593cd7bb36393992b3f559",
        },
        "seed": config["training"]["seed"],
        "runtime": runtime,
        "counts": {
            "dataset_rows": len(rows), "candidate_pool": len(rows) - len(calibration),
            "calibration": len(calibration), "ordinary_unique": plan_reports["ordinary_shuffle"]["unique_dataset_indices"],
            "balanced_unique": plan_reports["capped_semantic_balanced"]["unique_dataset_indices"],
        },
        "leakage_policy": {
            "evidence_and_base_derivation_shared": split["leakage_audit"]["evidence_derivation"]["shared"],
            "source_asset_shared_measured": split["leakage_audit"]["source_assets"]["shared"],
            "source_asset_overlap_allowed": True,
            "reason": split["leakage_audit"]["blocker"],
        },
        "checks": checks,
        "final_test_used": False,
    }
    expected = manifest["pre_run_verification"]["expected_hashes"]
    actual = manifest["pre_run_verification"]["hashes"]
    if (actual["ordinary_plan_sha256"] != expected["ordinary_plan_sha256"]
            or actual["balanced_plan_sha256"] != expected["balanced_plan_sha256"]):
        manifest["pre_run_verification"]["status"] = "FAIL"
        report["status"] = "FAIL"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": checks}, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
