"""Create the immutable full v0.2.3 plan after the repair-200 DEV gate."""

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
from scripts.prepare_v023_ordinary_200_plan import plan_row  # noqa: E402


TRAIN = ROOT / "research/datasets/sft-v0.2.3/train.jsonl"
PREFIX = ROOT / "research/training/v0.2.3/ordinary_repair_200_sample_plan.jsonl"
CALIBRATION = ROOT / "research/training/v0.2.3/post_smoke_internal_calibration_split.json"
OUTPUT = ROOT / "research/training/v0.2.3/ordinary_full_282_sample_plan.jsonl"
SEED = 20260928
WIDTH = 16
SPLIT_KEYS = ("evidence_ids", "base_example_sha256")


def main() -> int:
    rows = [json.loads(line) for line in TRAIN.read_text(encoding="utf-8").splitlines() if line]
    prefix = [json.loads(line) for line in PREFIX.read_text(encoding="utf-8").splitlines() if line]
    calibration = json.loads(CALIBRATION.read_text(encoding="utf-8"))
    calibration_lineage = set().union(*(
        lineage_ids(rows[index], SPLIT_KEYS) for index in calibration["calibration_indices"]
    ))
    eligible = [
        index for index in range(len(rows))
        if not (lineage_ids(rows[index], SPLIT_KEYS) & calibration_lineage)
    ]
    used = {index for item in prefix for index in item["dataset_indices"]}
    generator = torch.Generator().manual_seed(SEED)
    order = torch.randperm(len(rows), generator=generator).tolist()
    remaining = [index for index in order if index in eligible and index not in used]
    sequence = [index for item in prefix for index in item["dataset_indices"]] + remaining
    duplicate_padding = (-len(sequence)) % WIDTH
    sequence.extend(remaining[:duplicate_padding])

    output_rows = list(prefix)
    for start in range(len(prefix) * WIDTH, len(sequence), WIDTH):
        step = start // WIDTH + 1
        output_rows.append(plan_row(step, sequence[start:start + WIDTH], rows))
    if output_rows[:len(prefix)] != prefix:
        raise AssertionError("PREFIX_CHANGED")
    if set(sequence) != set(eligible):
        raise AssertionError("ELIGIBLE_COVERAGE_MISMATCH")
    if set(sequence) & set(calibration["calibration_indices"]):
        raise AssertionError("CALIBRATION_INDEX_OVERLAP")

    OUTPUT.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in output_rows) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "path": OUTPUT.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
        "prefix_sha256": hashlib.sha256(PREFIX.read_bytes()).hexdigest(),
        "prefix_identical": output_rows[:len(prefix)] == prefix,
        "optimizer_steps": len(output_rows),
        "micro_samples": len(sequence),
        "eligible_unique_indices": len(eligible),
        "unique_indices": len(set(sequence)),
        "duplicate_padding": duplicate_padding,
        "calibration_index_overlap": len(set(sequence) & set(calibration["calibration_indices"])),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
