"""Build a full-family replay plan that retains v0.2.9 paraphrase robustness."""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "research/datasets/sft-v0.2.8/train.jsonl"
ROBUST = ROOT / "research/datasets/sft-v0.2.9/train.jsonl"
VALIDATION = ROOT / "research/datasets/sft-v0.2.8/validation.jsonl"
OUTPUT = ROOT / "research/datasets/sft-v0.3.0"
SEED = 20261001
STEPS = 12


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def signature(row: dict[str, Any], decision_only: bool = False) -> str:
    value: Any = row["response"]["decision"] if decision_only else row["response"]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    rng = random.Random(SEED)
    base = read_jsonl(BASE)
    robust = [row for row in read_jsonl(ROBUST) if row.get("domain") == "v029_train_only_robustness"]
    train = [*base, *robust]
    base_pools: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(base):
        if row.get("domain") == "benchmark_v030":
            base_pools[str(row["task_family"])].append(index)
    families = sorted(base_pools)
    if len(families) != 14:
        raise ValueError(f"EXPECTED_14_BASE_FAMILIES:{families}")

    robust_pools: dict[str, list[int]] = defaultdict(list)
    offset = len(base)
    for relative_index, row in enumerate(robust):
        family = str(row["task_family"])
        decision = str(row["response"]["decision"])
        if family == "generation_resolution":
            key = "generation_absent" if decision == "INSUFFICIENT" else "generation_present"
        else:
            key = f"{family}_{'positive' if decision == 'SATISFIED' else 'negative'}"
        robust_pools[key].append(offset + relative_index)
    rotating = (
        "hpp_topology_positive", "hpp_hydrology_closure_negative",
        "hpp_hydrology_closure_positive", "generation_absent", "generation_present",
    )
    required = ("hpp_topology_negative", *rotating)
    if any(not robust_pools[key] for key in required):
        raise ValueError(f"EMPTY_ROBUST_POOL:{ {key: len(robust_pools[key]) for key in required} }")

    plan = []
    for step in range(1, STEPS + 1):
        indices = [rng.choice(base_pools[family]) for family in families]
        indices.append(rng.choice(robust_pools["hpp_topology_negative"]))
        indices.append(rng.choice(robust_pools[rotating[(step - 1) % len(rotating)]]))
        rng.shuffle(indices)
        chosen = [train[index] for index in indices]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1", "sampler": "v030_full_family_balanced_replay",
            "optimizer_step": step, "micro_sample_start": (step - 1) * 16,
            "micro_sample_end_exclusive": step * 16, "dataset_indices": indices,
            "example_ids": [row["example_id"] for row in chosen],
            "domains": [row.get("domain") for row in chosen],
            "task_families": [row.get("task_family") for row in chosen],
            "decisions": [row["response"]["decision"] for row in chosen],
            "exact_target_signatures": [signature(row) for row in chosen],
            "normalized_target_signatures": [signature(row, True) for row in chosen],
            "structural_signatures": [signature(row, True) for row in chosen],
            "tools_patterns": [[] for _ in chosen],
        })

    OUTPUT.mkdir(parents=True, exist_ok=True)
    train_path = OUTPUT / "train.jsonl"
    validation_path = OUTPUT / "validation.jsonl"
    plan_path = OUTPUT / "sample_plan.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, read_jsonl(VALIDATION))
    write_jsonl(plan_path, plan)
    manifest = {
        "schema": "ai-energy-grounded-sft/v9", "version": "v0.3.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "final_benchmark_used_for_generation": False,
        "base_dataset": "sft-v0.2.8 (v0.3.0 TRAIN split curriculum + safety)",
        "robustness_dataset": "sft-v0.2.9 TRAIN-only paraphrases",
        "train_examples": len(train), "base_examples": len(base), "robustness_examples": len(robust),
        "optimizer_steps": STEPS, "base_family_counts_per_plan": {family: STEPS for family in families},
        "robustness_pool_counts": {key: len(value) for key, value in robust_pools.items()},
        "files": {name: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path)} for name, path in {
            "train": train_path, "validation": validation_path, "sample_plan": plan_path,
        }.items()},
        "task_family_counts": dict(Counter(str(row.get("task_family")) for row in train)),
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
