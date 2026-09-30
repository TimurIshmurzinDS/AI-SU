"""Build a small TRAIN-only repair plan for v0.2.8 hard-gate failure classes."""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "research/datasets/sft-v0.2.8/train.jsonl"
OUTPUT = ROOT / "research/training/v0.2.8/repair_sample_plan.jsonl"
SEED = 20261001
STEPS = 8


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def signature(row: dict[str, Any], decision_only: bool = False) -> str:
    value: Any = row["response"]["decision"] if decision_only else row["response"]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    rows = read_jsonl(DATASET)
    rng = random.Random(SEED)

    def indices(family: str, decision: str, answer_contains: str) -> list[int]:
        result = [
            index for index, row in enumerate(rows)
            if row.get("domain") == "benchmark_v030"
            and row.get("task_family") == family
            and row["response"]["decision"] == decision
            and answer_contains in row["response"]["answer"]
        ]
        if not result:
            raise ValueError(f"EMPTY_REPAIR_POOL:{family}:{decision}:{answer_contains}")
        return result

    pools = {
        "partial_topology_satisfied": indices("hpp_topology", "SATISFIED", "river_relations=Ile"),
        "linked_closure_satisfied": indices("hpp_hydrology_closure", "SATISFIED", "RELATED_SAME_RIVER"),
        "missing_generation_not_zero": indices("generation_resolution", "INSUFFICIENT", "generation evidence absent"),
        "empty_topology_insufficient": indices("hpp_topology", "INSUFFICIENT", "river_relations=none"),
        "empty_closure_insufficient": indices("hpp_hydrology_closure", "INSUFFICIENT", "station_roles=none"),
    }
    widths = {
        "partial_topology_satisfied": 4,
        "linked_closure_satisfied": 4,
        "missing_generation_not_zero": 4,
        "empty_topology_insufficient": 2,
        "empty_closure_insufficient": 2,
    }
    plan = []
    for step in range(1, STEPS + 1):
        selected: list[int] = []
        classes: list[str] = []
        for name, width in widths.items():
            chosen = rng.choices(pools[name], k=width)
            selected.extend(chosen)
            classes.extend([name] * width)
        combined = list(zip(selected, classes))
        rng.shuffle(combined)
        selected = [item[0] for item in combined]
        classes = [item[1] for item in combined]
        chosen_rows = [rows[index] for index in selected]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1",
            "sampler": "v028_train_only_hard_gate_repair",
            "optimizer_step": step,
            "micro_sample_start": (step - 1) * 16,
            "micro_sample_end_exclusive": step * 16,
            "dataset_indices": selected,
            "example_ids": [row["example_id"] for row in chosen_rows],
            "domains": [row.get("domain") for row in chosen_rows],
            "task_families": [row.get("task_family") for row in chosen_rows],
            "decisions": [row["response"]["decision"] for row in chosen_rows],
            "exact_target_signatures": [signature(row) for row in chosen_rows],
            "normalized_target_signatures": [signature(row, True) for row in chosen_rows],
            "structural_signatures": [signature(row, True) for row in chosen_rows],
            "tools_patterns": [[] for _ in chosen_rows],
            "repair_classes": classes,
        })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in plan), encoding="utf-8")
    print(json.dumps({
        "path": OUTPUT.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
        "steps": STEPS,
        "micro_samples": STEPS * 16,
        "pools": {key: len(value) for key, value in pools.items()},
        "widths_per_step": widths,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
