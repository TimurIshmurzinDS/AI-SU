#!/usr/bin/env python3
"""Freeze hashes for the completed v0.2.2 sampler comparison artifacts."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "research/training/v0.2.2/comparison/result_manifest.json"

FILES = (
    "research/training/v0.2.2/comparison/comparison_manifest.json",
    "research/training/v0.2.2/comparison/preflight.json",
    "research/training/v0.2.2/comparison/experiment_gate_v2.json",
    "research/training/v0.2.2/comparison/ordinary_shuffle_sample_plan.jsonl",
    "research/training/v0.2.2/comparison/capped_semantic_balanced_sample_plan.jsonl",
    "research/training/v0.2.2/comparison/internal_calibration_split.json",
    "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-a-ordinary-100/run_manifest.json",
    "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-a-ordinary-100/fixed_plan_step_telemetry.jsonl",
    "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-b-balanced-100/run_manifest.json",
    "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-b-balanced-100/fixed_plan_step_telemetry.jsonl",
    "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-a-ordinary-100/checkpoint-100/adapter_model.safetensors",
    "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-b-balanced-100/checkpoint-100/adapter_model.safetensors",
    "research/runs/calibration-v0.2.2/comparison-a-ordinary-100/raw_predictions_internal_calibration.jsonl",
    "research/runs/calibration-v0.2.2/comparison-a-ordinary-100/summary_internal_calibration.json",
    "research/runs/calibration-v0.2.2/comparison-b-balanced-100/raw_predictions_internal_calibration.jsonl",
    "research/runs/calibration-v0.2.2/comparison-b-balanced-100/summary_internal_calibration.json",
    "research/training/v0.2.2/comparison/ab_comparison_report.json",
    "research/training/v0.2.2/comparison/ab_comparison_report.md",
    "research/training/v0.2.2/comparison/structural_diagnostics/base_v2.json",
    "research/training/v0.2.2/comparison/structural_diagnostics/a_ordinary_v2.json",
    "research/training/v0.2.2/comparison/structural_diagnostics/b_balanced_v2.json",
    "research/training/v0.2.2/comparison/structural_diagnostics/structural_report.json",
    "research/training/v0.2.2/comparison/structural_diagnostics/structural_report.md",
    "research/diagnose_v022_structural_generation.py",
    "scripts/report_v022_sampler_comparison.py",
    "scripts/report_v022_structural_diagnostics.py",
    "scripts/freeze_v022_comparison_results.py",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    missing = [path for path in FILES if not (ROOT / path).is_file()]
    if missing:
        raise SystemExit(f"MISSING_RESULT_ARTIFACTS:{missing}")
    preflight = json.loads(
        (ROOT / "research/training/v0.2.2/comparison/preflight.json").read_text(encoding="utf-8")
    )
    comparison = json.loads(
        (ROOT / "research/training/v0.2.2/comparison/ab_comparison_report.json").read_text(encoding="utf-8")
    )
    structural = json.loads(
        (ROOT / "research/training/v0.2.2/comparison/structural_diagnostics/structural_report.json").read_text(encoding="utf-8")
    )
    if preflight["status"] != "PASS":
        raise SystemExit("PREFLIGHT_NOT_PASS")
    if comparison["decision"]["pass_to_dev"]:
        raise SystemExit("UNEXPECTED_DEV_PASS")
    if structural["next_gate"]["dev"] != "FAIL":
        raise SystemExit("UNEXPECTED_STRUCTURAL_DEV_GATE")
    entries = {
        relative: {
            "sha256": sha256(ROOT / relative),
            "bytes": (ROOT / relative).stat().st_size,
        }
        for relative in FILES
    }
    manifest = {
        "schema": "ai-energy-v022-comparison-result-freeze/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "frozen_evaluation_contract_commit": "e832848f6352935fd8d9dea5ba2184c5acfe443d",
        "comparison_design_commit": "a8ce3679631416584c8d09f913ac1940d71f191b",
        "fixed_plan_runtime_commit": "5804ad9e05949bda73c7de3bba0adc7da40c8c9f",
        "comparison_runtime_commit": "6bcbd6756645cf7c5dc2140c8f4105dae4ad1e71",
        "calibration_metric_commit": "00a3c4c91afc8b4c03f021a1dd36446a89374118",
        "preflight": "PASS",
        "comparison_case": comparison["decision"]["case"],
        "dev_gate": "FAIL",
        "full_training_gate": "FAIL",
        "dev_used": False,
        "final_test_read_or_used": False,
        "files": entries,
    }
    OUTPUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(OUTPUT),
        "files": len(entries),
        "manifest_sha256": sha256(OUTPUT),
        "dev_gate": manifest["dev_gate"],
        "full_training_gate": manifest["full_training_gate"],
    }, indent=2))


if __name__ == "__main__":
    main()
