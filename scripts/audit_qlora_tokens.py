"""Measure exact Qwen chat-template sequence lengths before QLoRA training."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from transformers import AutoTokenizer


ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.qlora_data import training_sequence  # noqa: E402
DEFAULT_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"
DEFAULT_OUTPUT = ROOT / "research/experiments/v0.2.1/token_audit.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values: list[int], fraction: float) -> int:
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    model = config["model"]
    max_length = int(config["tokenization"]["max_sequence_length"])
    tokenizer = AutoTokenizer.from_pretrained(
        model["base_model"], revision=model["revision"], cache_dir=args.cache_dir,
        trust_remote_code=bool(model.get("trust_remote_code", False)),
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    lengths: list[int] = []
    by_split: dict[str, dict[str, Any]] = {}
    by_task: Counter[str] = Counter()
    truncated_by_task: Counter[str] = Counter()
    for split in ("train", "validation", "test"):
        path = ROOT / config["dataset"][split]
        split_lengths = []
        for row in read_jsonl(path):
            length = len(training_sequence(tokenizer, row["messages"])["input_ids"])
            lengths.append(length)
            split_lengths.append(length)
            task = str(row.get("task_type") or "unknown")
            by_task[task] += 1
            if length > max_length:
                truncated_by_task[task] += 1
        by_split[split] = {
            "examples": len(split_lengths),
            "max": max(split_lengths) if split_lengths else 0,
            "over_limit": sum(value > max_length for value in split_lengths),
        }
    over = sum(value > max_length for value in lengths)
    payload = {
        "schema": "ai-energy-token-audit/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": args.config.relative_to(ROOT).as_posix(),
        "config_sha256": sha(args.config),
        "model_id": model["base_model"],
        "model_revision": model["revision"],
        "tokenizer_revision": model["tokenizer_revision"],
        "chat_template": "model prompt template with enable_thinking=false; assistant-only labels",
        "examples": len(lengths),
        "max_sequence_length": max_length,
        "percentiles": {key: percentile(lengths, value) for key, value in {
            "p50": 0.50, "p75": 0.75, "p90": 0.90,
            "p95": 0.95, "p99": 0.99,
        }.items()},
        "max": max(lengths),
        "truncation_count": over,
        "truncation_percentage": 100.0 * over / len(lengths),
        "by_split": by_split,
        "truncated_by_task_type": dict(sorted(truncated_by_task.items())),
        "task_counts": dict(sorted(by_task.items())),
        "passed": over == 0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
