"""Fail-closed preflight for the v0.2.8 benchmark curriculum."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research.fixed_sample_plan import load_fixed_sample_plan
from research.qlora_data import training_sequence

CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.8.json"
OUTPUT = ROOT / "research/training/v0.2.8/preflight.json"
REQUIRED_KEYS = ("decision", "answer", "evidence_refs", "unsupported_claims")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    dataset_manifest_path = ROOT / config["dataset"]["manifest"]
    benchmark_manifest_path = ROOT / config["benchmark"]["manifest"]
    dataset_manifest = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))
    checks = {
        "dataset_manifest_hash_matches_config": sha(dataset_manifest_path) == config["dataset"]["manifest_sha256"],
        "benchmark_manifest_hash_matches_config": sha(benchmark_manifest_path) == config["benchmark"]["manifest_sha256"],
    }
    for name, metadata in dataset_manifest["files"].items():
        checks[f"dataset_{name}_hash_matches_manifest"] = sha(ROOT / metadata["path"]) == metadata["sha256"]

    train = read_jsonl(ROOT / config["dataset"]["train"])
    tokenizer = AutoTokenizer.from_pretrained(
        config["model"]["base_model"], revision=config["model"]["tokenizer_revision"],
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    lengths: list[int] = []
    label_lengths: list[int] = []
    decoded_spans: list[dict[str, Any]] = []
    invalid_targets: list[str] = []
    for row in train:
        sequence = training_sequence(tokenizer, row["messages"])
        supervised = [token for token, label in zip(sequence["input_ids"], sequence["labels"]) if label != -100]
        decoded = tokenizer.decode(supervised[:-1], skip_special_tokens=False)
        lengths.append(len(sequence["input_ids"]))
        label_lengths.append(len(supervised))
        try:
            parsed = json.loads(decoded)
        except json.JSONDecodeError:
            invalid_targets.append(str(row["example_id"]))
            continue
        if tuple(parsed.keys()) != REQUIRED_KEYS or parsed != row["response"]:
            invalid_targets.append(str(row["example_id"]))
        if len(decoded_spans) < 24:
            decoded_spans.append({
                "example_id": row["example_id"], "task_family": row.get("task_family"),
                "prompt_boundary": len(sequence["input_ids"]) - len(supervised),
                "supervised_token_count_including_eos": len(supervised),
                "decoded_supervised_span": decoded,
            })

    plan_path = ROOT / dataset_manifest["files"]["sample_plan"]["path"]
    indices, plan = load_fixed_sample_plan(
        plan_path, dataset_size=len(train),
        expected_micro_samples_per_step=int(config["training"]["gradient_accumulation_steps"]),
        dataset_example_ids=[row["example_id"] for row in train],
    )
    family_counts = Counter(str(train[index].get("task_family")) for index in indices)
    curriculum_sample_counts = Counter(
        str(train[index].get("task_family"))
        for index in indices
        if train[index].get("domain") == "benchmark_v030"
    )
    curriculum_families = sorted({str(row.get("task_family")) for row in train if row.get("domain") == "benchmark_v030"})
    checks.update({
        "all_targets_full_four_key_json": not invalid_targets,
        "no_sequence_truncation": max(lengths) <= int(config["tokenization"]["max_sequence_length"]),
        "sample_plan_has_50_steps": plan["optimizer_steps"] == 50,
        "sample_plan_has_800_micro_samples": len(indices) == 800,
        "all_14_benchmark_families_present": len(curriculum_families) == 14,
        "every_benchmark_family_sampled_each_step": all(
            curriculum_sample_counts[family] == 50 for family in curriculum_families
        ),
        "sealed_final_not_dataset_input": "final" not in config["dataset"] and "test" not in config["dataset"],
    })
    payload = {
        "schema": "ai-energy-v028-preflight/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": CONFIG.relative_to(ROOT).as_posix(), "config_sha256": sha(CONFIG),
        "checks": checks, "passed": all(checks.values()),
        "train_examples": len(train), "max_sequence_tokens": max(lengths),
        "supervised_tokens": {"min": min(label_lengths), "max": max(label_lengths)},
        "curriculum_families": curriculum_families,
        "sampled_curriculum_family_counts": dict(sorted(curriculum_sample_counts.items())),
        "sampled_family_counts": dict(sorted(family_counts.items())),
        "fixed_plan": plan, "invalid_target_ids": invalid_targets,
        "decoded_supervised_span_sample": decoded_spans,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in (
        "passed", "checks", "train_examples", "max_sequence_tokens", "supervised_tokens",
        "sampled_family_counts", "fixed_plan",
    )}, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
