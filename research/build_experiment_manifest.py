"""Build the immutable v0.2.1 experiment contract from frozen manifests."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "research/experiments/v0.2.1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def main() -> int:
    benchmark_path = ROOT / "research/benchmarks/v0.2.1/manifest.json"
    dataset_path = ROOT / "research/datasets/sft-v0.2.1/manifest.json"
    snapshot_path = ROOT / "research/snapshots/v0.2/manifest.json"
    evaluation_path = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
    training_path = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"
    scoring_path = ROOT / "research/evaluation.py"
    benchmark = load("research/benchmarks/v0.2.1/manifest.json")
    dataset = load("research/datasets/sft-v0.2.1/manifest.json")
    snapshot = load("research/snapshots/v0.2/manifest.json")
    evaluation = load("research/configs/baseline_evaluation_v0.2.1.json")
    training = load("research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json")
    packages = {}
    for name in ("torch", "transformers", "peft", "trl", "accelerate", "bitsandbytes", "datasets"):
        packages[name] = importlib.metadata.version(name)
    payload = {
        "schema": "ai-energy-experiment-manifest/v1",
        "experiment_id": "ai-energy-qwen3-8b-qlora-v0.2.1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "FROZEN_PRE_TRAINING",
        "scope": "Ile-Balkhash basin; evidence snapshot through 2026-09-26; no NISVR",
        "snapshot": {"id": snapshot["snapshot_id"], "path": "research/snapshots/v0.2/manifest.json", "sha256": sha256(snapshot_path)},
        "dataset": {"id": dataset.get("dataset_id", "sft-v0.2.1"), "path": "research/datasets/sft-v0.2.1/manifest.json", "sha256": sha256(dataset_path), "examples": dataset.get("examples") or dataset.get("counts")},
        "benchmark": {
            "id": "system-bench-v0.2.1", "path": "research/benchmarks/v0.2.1/manifest.json",
            "sha256": sha256(benchmark_path), "dev_task_ids": benchmark["dev_task_ids"],
            "final_test_task_ids": benchmark["final_test_task_ids"], "checkpoint_selection": "DEV_ONLY",
            "final_test_usage": "A/B/C baseline once before training; selected D/E once after DEV-only selection",
        },
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "model": evaluation["model"],
        "configs": {
            "evaluation": {"path": str(evaluation_path.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256(evaluation_path)},
            "training": {"path": str(training_path.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256(training_path)},
            "scoring": {"path": str(scoring_path.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256(scoring_path)},
        },
        "retrieval": {
            "ordinary": "deterministic token-overlap top-4",
            "evidence_pipeline": "exact canonical facility/station identity followed by task-bound structured evidence",
            "corpus": "frozen snapshot-derived evidence corpus",
            "evidence_token_budget": evaluation["model"]["evidence_token_budget"],
            "max_input_tokens": evaluation["model"]["max_input_tokens"],
        },
        "seed": training["training"]["seed"],
        "generation": {key: evaluation["model"][key] for key in ("temperature", "do_sample", "max_new_tokens", "enable_thinking")},
        "dev_selection_metric": {
            "name": "grounded_composite_v1",
            "formula": "0.25*decision_correct + 0.20*answer_correct + 0.15*provenance_correct + 0.10*store_selection_correct + 0.10*entity_resolution_correct + 0.10*abstention_f1 + 0.10*faithful",
            "tie_breakers": ["provenance_correct", "faithful", "answer_correct", "lower_checkpoint_step"],
        },
        "hardware": training["hardware_target"],
        "software": {"python": platform.python_version(), "platform": platform.platform(), **packages},
        "immutable_inputs": True,
    }
    EXPERIMENT.mkdir(parents=True, exist_ok=True)
    output = EXPERIMENT / "experiment_manifest.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"path": str(output), "sha256": sha256(output), "git_commit": payload["git_commit"], "dev": len(benchmark["dev_task_ids"]), "test": len(benchmark["final_test_task_ids"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
