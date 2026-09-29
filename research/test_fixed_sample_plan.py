import json
from pathlib import Path

import pytest

from research.fixed_sample_plan import load_fixed_sample_plan, resume_suffix


def write_plan(path: Path) -> None:
    rows = [
        {
            "sampler": "ordinary_shuffle",
            "optimizer_step": step,
            "micro_sample_start": (step - 1) * 2,
            "micro_sample_end_exclusive": step * 2,
            "dataset_indices": indices,
        }
        for step, indices in [(1, [4, 1]), (2, [3, 0]), (3, [2, 5])]
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_fixed_plan_replay_and_resume_suffix(tmp_path: Path) -> None:
    plan = tmp_path / "plan.jsonl"
    write_plan(plan)
    indices, metadata = load_fixed_sample_plan(
        plan, dataset_size=6, expected_micro_samples_per_step=2,
    )
    assert indices == [4, 1, 3, 0, 2, 5]
    assert metadata["optimizer_steps"] == 3
    assert metadata["unique_dataset_indices"] == 6
    assert resume_suffix(indices, global_step=0, micro_samples_per_step=2) == indices
    assert resume_suffix(indices, global_step=1, micro_samples_per_step=2) == [3, 0, 2, 5]
    assert resume_suffix(indices, global_step=3, micro_samples_per_step=2) == []


def test_fixed_plan_rejects_bad_step_boundary(tmp_path: Path) -> None:
    plan = tmp_path / "plan.jsonl"
    write_plan(plan)
    rows = [json.loads(line) for line in plan.read_text(encoding="utf-8").splitlines()]
    rows[1]["optimizer_step"] = 4
    plan.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="NON_SEQUENTIAL_OPTIMIZER_STEP"):
        load_fixed_sample_plan(plan, dataset_size=6, expected_micro_samples_per_step=2)
