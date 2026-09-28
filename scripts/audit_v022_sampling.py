"""Audit deterministic TRAIN-only sampling for the v0.2.2 repair smoke."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import torch
from torch.utils.data import WeightedRandomSampler


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.train_qwen3_qlora import read_jsonl, row_sampling_weight  # noqa: E402

CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"
OUTPUT = ROOT / "research/training/v0.2.2/sampling_audit.json"


def evidence_mode(row: dict) -> str:
    prompt = str(row["messages"][1]["content"])
    return "E" if "Evidence mode: E_QLORA_EVIDENCE_PIPELINE" in prompt else "D"


def draw(weights: list[float], count: int, seed: int) -> list[int]:
    generator = torch.Generator().manual_seed(seed)
    return list(WeightedRandomSampler(
        torch.as_tensor(weights, dtype=torch.double), count, replacement=True, generator=generator
    ))


def distribution(rows: list[dict], indices: list[int]) -> dict:
    selected = [rows[index] for index in indices]
    return {
        "draws": len(selected),
        "unique_examples": len(set(indices)),
        "domain": dict(sorted(Counter(row["domain"] for row in selected).items())),
        "task_family": dict(sorted(Counter(row["task_family"] for row in selected).items())),
        "evidence_mode": dict(sorted(Counter(evidence_mode(row) for row in selected).items())),
    }


def main() -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    rows = read_jsonl(ROOT / config["dataset"]["train"])
    policy = config["sampling"]
    weights = [row_sampling_weight(row, policy) for row in rows]
    seed = int(config["training"]["seed"])
    smoke_draws = int(config["smoke"]["optimizer_steps"]) * int(
        config["training"]["gradient_accumulation_steps"]
    )
    first = draw(weights, smoke_draws, seed)
    second = draw(weights, smoke_draws, seed)
    full = draw(weights, len(rows), seed)
    payload = {
        "schema": "ai-energy-sampling-audit/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "policy": policy,
        "dataset_rows": len(rows),
        "weight_range": {"min": min(weights), "max": max(weights)},
        "resume_prefix_deterministic": first == second,
        "source_distribution": distribution(rows, list(range(len(rows)))),
        "smoke_distribution": distribution(rows, first),
        "one_epoch_draw_distribution": distribution(rows, full),
        "dev_content_used": False,
        "duplicate_dataset_rows_created": False,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["resume_prefix_deterministic"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
