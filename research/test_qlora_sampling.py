from __future__ import annotations

import json
from pathlib import Path

import torch
from torch.utils.data import WeightedRandomSampler

from research.train_qwen3_qlora import row_sampling_weight


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"


def _row(domain: str, mode: str) -> dict:
    return {
        "example_id": f"test-{domain}-{mode}",
        "domain": domain,
        "messages": [
            {"role": "system", "content": "test"},
            {"role": "user", "content": f"Evidence mode: {mode}"},
        ],
    }


def test_configured_weights() -> None:
    policy = json.loads(CONFIG.read_text(encoding="utf-8"))["sampling"]
    assert row_sampling_weight(_row("hpp_hydrology", "D_BASE_MODEL"), policy) == 5.0
    assert row_sampling_weight(_row("hpp_hydrology", "E_QLORA_EVIDENCE_PIPELINE"), policy) == 7.5
    assert row_sampling_weight(_row("negative", "E_QLORA_EVIDENCE_PIPELINE"), policy) == 7.5
    assert row_sampling_weight(_row("station_hydrology", "D_BASE_MODEL"), policy) == 0.6


def test_weighted_draw_is_seed_reproducible() -> None:
    weights = torch.tensor([0.6, 1.0, 5.0, 7.5], dtype=torch.double)

    def draw() -> list[int]:
        generator = torch.Generator().manual_seed(20260928)
        return list(WeightedRandomSampler(weights, 128, replacement=True, generator=generator))

    assert draw() == draw()


if __name__ == "__main__":
    test_configured_weights()
    test_weighted_draw_is_seed_reproducible()
    print("PASS: deterministic weighted sampling regression tests")
