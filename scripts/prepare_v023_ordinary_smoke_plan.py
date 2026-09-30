"""Freeze the ordinary-shuffle sample order for the v0.2.3 100-step smoke."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import torch


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "research/datasets/sft-v0.2.3/train.jsonl"
OUTPUT = ROOT / "research/training/v0.2.3/ordinary_smoke_100_sample_plan.jsonl"
SEED = 20260928
OPTIMIZER_STEPS = 100
MICRO_SAMPLES_PER_STEP = 16


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main() -> int:
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line]
    draw_count = OPTIMIZER_STEPS * MICRO_SAMPLES_PER_STEP
    if len(rows) < draw_count:
        raise ValueError(f"DATASET_TOO_SMALL:{len(rows)}:{draw_count}")
    generator = torch.Generator().manual_seed(SEED)
    indices = torch.randperm(len(rows), generator=generator).tolist()[:draw_count]
    plan = []
    for step in range(1, OPTIMIZER_STEPS + 1):
        start = (step - 1) * MICRO_SAMPLES_PER_STEP
        end = step * MICRO_SAMPLES_PER_STEP
        selected = indices[start:end]
        batch = [rows[index] for index in selected]
        targets = [json.dumps(row["response"], ensure_ascii=False, sort_keys=True) for row in batch]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1",
            "sampler": "ordinary_shuffle",
            "seed": SEED,
            "optimizer_step": step,
            "micro_sample_start": start,
            "micro_sample_end_exclusive": end,
            "dataset_indices": selected,
            "example_ids": [row["example_id"] for row in batch],
            "domains": [row["domain"] for row in batch],
            "task_families": [row["task_family"] for row in batch],
            "decisions": [row["response"]["decision"] for row in batch],
            "exact_target_signatures": [digest(target) for target in targets],
            "normalized_target_signatures": [digest(target.casefold()) for target in targets],
            "structural_signatures": [
                digest("|".join(sorted(row["response"]))) for row in batch
            ],
            "tools_patterns": [
                ",".join(row["deterministic_envelope"]["expected_external_response"].get("tools") or [])
                for row in batch
            ],
        })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in plan) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "path": OUTPUT.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
        "optimizer_steps": OPTIMIZER_STEPS,
        "micro_samples": draw_count,
        "unique_dataset_indices": len(set(indices)),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
