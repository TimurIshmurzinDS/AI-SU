"""Validation and deterministic replay for precomputed training sample plans."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_fixed_sample_plan(
    path: Path,
    *,
    dataset_size: int,
    expected_micro_samples_per_step: int,
    dataset_example_ids: list[str] | None = None,
) -> tuple[list[int], dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not rows:
        raise ValueError("EMPTY_FIXED_SAMPLE_PLAN")

    flat: list[int] = []
    sampler_name = rows[0].get("sampler")
    for expected_step, row in enumerate(rows, start=1):
        if row.get("optimizer_step") != expected_step:
            raise ValueError(
                f"NON_SEQUENTIAL_OPTIMIZER_STEP:{row.get('optimizer_step')}:{expected_step}"
            )
        if row.get("sampler") != sampler_name:
            raise ValueError(f"MIXED_SAMPLER_NAMES:{row.get('sampler')}:{sampler_name}")
        indices = row.get("dataset_indices")
        if not isinstance(indices, list) or len(indices) != expected_micro_samples_per_step:
            raise ValueError(
                f"INVALID_STEP_WIDTH:{expected_step}:{len(indices) if isinstance(indices, list) else 'NOT_LIST'}"
            )
        start = (expected_step - 1) * expected_micro_samples_per_step
        end = expected_step * expected_micro_samples_per_step
        if row.get("micro_sample_start") != start or row.get("micro_sample_end_exclusive") != end:
            raise ValueError(f"INVALID_MICRO_SAMPLE_BOUNDARY:{expected_step}")
        for index in indices:
            if not isinstance(index, int) or not 0 <= index < dataset_size:
                raise ValueError(f"DATASET_INDEX_OUT_OF_RANGE:{expected_step}:{index}:{dataset_size}")
        recorded_ids = row.get("example_ids")
        if dataset_example_ids is not None:
            actual_ids = [dataset_example_ids[index] for index in indices]
            if recorded_ids != actual_ids:
                raise ValueError(f"SAMPLE_PLAN_EXAMPLE_ID_MISMATCH:{expected_step}")
        flat.extend(indices)

    metadata = {
        "path": path.as_posix(),
        "sha256": sha256_file(path),
        "sampler": sampler_name,
        "optimizer_steps": len(rows),
        "micro_samples_per_step": expected_micro_samples_per_step,
        "micro_samples": len(flat),
        "unique_dataset_indices": len(set(flat)),
        "resume_contract": (
            "Trainer replays the identical flattened sampler sequence; on checkpoint resume, "
            "Transformers skips global_step * gradient_accumulation_steps micro-batches."
        ),
    }
    return flat, metadata


def resume_suffix(indices: list[int], *, global_step: int, micro_samples_per_step: int) -> list[int]:
    if global_step < 0:
        raise ValueError("NEGATIVE_GLOBAL_STEP")
    offset = global_step * micro_samples_per_step
    if offset > len(indices):
        raise ValueError(f"RESUME_PAST_PLAN:{offset}:{len(indices)}")
    return indices[offset:]
