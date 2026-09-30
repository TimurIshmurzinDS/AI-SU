"""Extend the immutable 100-step ordinary plan to 200 steps without changing its prefix."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import torch


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.prepare_v022_sampler_comparison import lineage_ids  # noqa: E402
from scripts.prepare_v023_ordinary_smoke_plan import digest  # noqa: E402


TRAIN = ROOT / "research/datasets/sft-v0.2.3/train.jsonl"
PREFIX = ROOT / "research/training/v0.2.3/ordinary_smoke_100_sample_plan.jsonl"
CALIBRATION = ROOT / "research/training/v0.2.3/post_smoke_internal_calibration_split.json"
OUTPUT = ROOT / "research/training/v0.2.3/ordinary_repair_200_sample_plan.jsonl"
SEED = 20260928
WIDTH = 16
SPLIT_KEYS = ("evidence_ids", "base_example_sha256")


def plan_row(step: int, selected: list[int], rows: list[dict]) -> dict:
    batch = [rows[index] for index in selected]
    targets = [json.dumps(row["response"], ensure_ascii=False, sort_keys=True) for row in batch]
    return {
        "schema": "ai-energy-fixed-sample-plan/v1", "sampler": "ordinary_shuffle",
        "seed": SEED, "optimizer_step": step,
        "micro_sample_start": (step - 1) * WIDTH,
        "micro_sample_end_exclusive": step * WIDTH,
        "dataset_indices": selected,
        "example_ids": [row["example_id"] for row in batch],
        "domains": [row["domain"] for row in batch],
        "task_families": [row["task_family"] for row in batch],
        "decisions": [row["response"]["decision"] for row in batch],
        "exact_target_signatures": [digest(target) for target in targets],
        "normalized_target_signatures": [digest(target.casefold()) for target in targets],
        "structural_signatures": [digest("|".join(sorted(row["response"]))) for row in batch],
        "tools_patterns": [
            ",".join(row["deterministic_envelope"]["expected_external_response"].get("tools") or [])
            for row in batch
        ],
    }


def main() -> int:
    rows = [json.loads(line) for line in TRAIN.read_text(encoding="utf-8").splitlines() if line]
    prefix = [json.loads(line) for line in PREFIX.read_text(encoding="utf-8").splitlines() if line]
    calibration = json.loads(CALIBRATION.read_text(encoding="utf-8"))
    calibration_lineage = set().union(*(
        lineage_ids(rows[index], SPLIT_KEYS) for index in calibration["calibration_indices"]
    ))
    used = {index for item in prefix for index in item["dataset_indices"]}
    generator = torch.Generator().manual_seed(SEED)
    order = torch.randperm(len(rows), generator=generator).tolist()
    extension = [
        index for index in order
        if index not in used and not (lineage_ids(rows[index], SPLIT_KEYS) & calibration_lineage)
    ][:1600]
    if len(extension) != 1600:
        raise RuntimeError(f"INSUFFICIENT_EXTENSION_ROWS:{len(extension)}")
    output_rows = list(prefix)
    for step in range(101, 201):
        start = (step - 101) * WIDTH
        output_rows.append(plan_row(step, extension[start:start + WIDTH], rows))
    if output_rows[:100] != prefix:
        raise AssertionError("PREFIX_CHANGED")
    OUTPUT.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in output_rows) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "path": OUTPUT.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
        "prefix_sha256": hashlib.sha256(PREFIX.read_bytes()).hexdigest(),
        "prefix_identical": output_rows[:100] == prefix,
        "optimizer_steps": len(output_rows),
        "unique_indices": len({index for item in output_rows for index in item["dataset_indices"]}),
        "calibration_index_overlap": len(set(extension) & set(calibration["calibration_indices"])),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
